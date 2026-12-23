"""Resume historiales locales de Git sin enviar código al modelo."""

import argparse
import json
import os
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# Only additions in implementation/configuration files count as leads.
# Keep the patterns specific: a generic word like "bucket" is not evidence.
CLOUD = {
    "AWS S3": r"@aws-sdk/client-s3\b|\bS3Client\b|aws_s3_bucket\b|AWS::S3::|boto3\.(?:client|resource)\(['\"]s3",
    "AWS Lambda": r"aws_lambda_function\b|AWS::Lambda::|aws-cdk-lib/aws-lambda\b|@aws-sdk/client-lambda",
    "Amazon Bedrock": r"bedrock-runtime|aws_bedrockagent_|AWS::Bedrock::|BedrockRuntimeClient",
    "Amazon DynamoDB": r"aws_dynamodb_table|AWS::DynamoDB::|@aws-sdk/client-dynamodb|DynamoDBClient",
    "Amazon SQS": r"aws_sqs_queue|AWS::SQS::|@aws-sdk/client-sqs|\bSQSClient\b",
    "Amazon ECS": r"aws_ecs_(?:service|task_definition)|AWS::ECS::|aws-actions/amazon-ecs",
    "Amazon RDS": r"aws_db_instance|aws_rds_cluster|AWS::RDS::",
    "Amazon API Gateway": r"aws_api_gateway_|aws_apigatewayv2_|AWS::ApiGateway",
    "AWS": r"@aws-sdk/|\bboto3\.|\baws-cdk-lib\b|aws-actions/|\.amazonaws\.com\b|\baws_(?:ecs|rds|iam|eks|apigatewayv2)_",
    "Azure Blob Storage": r"@azure/storage-blob|azure\.storage\.blob|Azure\.Storage\.Blobs|azurerm_storage_blob",
    "Azure Functions": r"@azure/functions|azure\.functions|Microsoft\.Azure\.Functions|azurerm_(?:linux|windows)_function_app",
    "Azure OpenAI": r"AzureOpenAI\(|\.openai\.azure\.com",
    "Azure": r"@azure/|\bazurerm_|\bAzure\.Identity|azure/login|\.azure\.com\b|\.windows\.net\b",
    "Google Cloud Storage": r"@google-cloud/storage|google\.cloud\.storage|google_storage_bucket|storage\.googleapis\.com",
    "Google Cloud Run": r"google_cloud_run(?:_v2)?_service|gcloud run deploy|google-github-actions/deploy-cloudrun",
    "Google Vertex AI": r"google\.cloud\.aiplatform|aiplatform\.googleapis\.com|\bvertexai\.init",
    "Google BigQuery": r"google\.cloud\.bigquery|google_bigquery_|@google-cloud/bigquery",
    "Google Cloud": r"@google-cloud/|google\.cloud\.|google-github-actions/|\.googleapis\.com\b|google_(?:bigquery|pubsub|compute)_",
    "Firebase": r"firebase-admin|firebase/(?:auth|app|firestore)|firebase_admin\b",
    "Cloudflare": r"cloudflare_workers_|@cloudflare/|api\.cloudflare\.com",
}
THIRD_PARTY = {
    "Stripe": r"\bstripe\.(?:checkout|paymentIntents|webhooks)|api\.stripe\.com|\bnew Stripe\(",
    "HubSpot": r"@hubspot/api-client|api\.hubapi\.com|hubspot\.crm\.",
    "Slack": r"@slack/web-api|slack_sdk|slack\.com/api/|hooks\.slack\.com",
    "OpenAI": r"api\.openai\.com|\bOpenAI\(|from openai import",
    "GitHub API": r"api\.github\.com|@octokit/|\bOctokit\(",
    "Salesforce": r"\.salesforce\.com/services/|simple_salesforce",
    "Sentry": r"@sentry/|sentry_sdk\.init|Sentry\.init",
    "Twilio": r"api\.twilio\.com|from twilio\.rest|twilio\.messages",
}
PATTERNS = [
    (name, re.compile(pattern, re.IGNORECASE)) for name, pattern in {**CLOUD, **THIRD_PARTY}.items()
]
SKIP = re.compile(
    r"(^|/)test_[^/]+\.py$|(^|/)(?:tests?|__tests__|fixtures?|mocks?|examples?|docs?|dist|build|vendor|node_modules|generated|coverage|samples?)/|[._-](?:spec|test)\.|\.min\.|\.lock\b",
    re.IGNORECASE,
)
SOURCE = re.compile(
    r"\.(?:[cm]?[jt]sx?|py|go|java|cs|rb|php|scala|swift|kt|rs|sh|ya?ml|tf|bicep|toml|dart|sql|vue|svelte|gradle|exs?)$|(?:^|/)Dockerfile$",
    re.IGNORECASE,
)
BOT = re.compile(r"\[bot\]|\b(?:dependabot|renovate|github-actions|bot)\b", re.IGNORECASE)
KIND = re.compile(r"^(feat|fix|perf|refactor|test|ci)(?:\([^)]*\))?!?:", re.IGNORECASE)
LOG = "%H%x00%at%x00%aN%x00%aE%x00%s%x00%(trailers:key=Co-authored-by,valueonly,unfold)"


def git(repo, *args):
    cmd = ["git", "-C", str(repo), "--no-pager", *args]
    return subprocess.run(cmd, capture_output=True, check=True).stdout


def integrations(repo, commits):
    """Batch patches locally. Keep only the service labels per commit."""
    for start in range(0, len(commits), 32):
        batch = commits[start : start + 32]
        cmd = [
            "git",
            "-C",
            str(repo),
            "diff-tree",
            "--stdin",
            "--root",
            "-r",
            "-p",
            "-U0",
            "--no-renames",
            "--no-abbrev",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            proc.stdin.write(("\n".join(batch) + "\n").encode())
            proc.stdin.close()
            sha = None
            enabled = False
            for raw in proc.stdout:
                if raw.startswith(b"diff --git "):
                    enabled = False
                elif raw.startswith(b"+++ b/"):
                    path = raw[6:].decode("utf-8", "replace").rstrip()
                    enabled = SOURCE.search(path) and not SKIP.search(path)
                elif sha and enabled and raw.startswith(b"+") and len(raw) < 3000:
                    line = raw[1:].decode("utf-8", "replace").lstrip()
                    if line.startswith(("#", "//", "/*", "*", "--")):
                        continue
                    for name, pattern in PATTERNS:
                        if pattern.search(line):
                            yield sha, name
                            break  # prefer specific service over generic provider
                elif raw[:1] in b"0123456789abcdef" and len(raw) in (41, 65):
                    candidate = raw.strip().decode("ascii", "ignore")
                    if candidate in batch:
                        sha, enabled = candidate, False
            if proc.wait():
                raise ValueError("No se pudieron analizar los cambios locales.")


def analyze(args):
    now = datetime.now(timezone.utc)
    authors = {a.strip().casefold() for a in args.author}
    people, seen, mine, products, warnings = {}, set(), {}, {}, []
    for spec in args.repo:
        label, sep, path = spec.partition("=")
        if not sep or not path or not label.strip():
            raise ValueError("Usa --repo 'Producto=/ruta/al/clon'")
        repo = Path(path).expanduser().resolve()
        if git(repo, "rev-parse", "--show-toplevel").decode().strip() != str(repo):
            raise ValueError("Indica la raíz de cada clon, no una subcarpeta.")
        if git(repo, "rev-parse", "--is-shallow-repository").strip() == b"true":
            warnings.append(f"{label}: historial superficial, las cifras son parciales.")
        ref = (
            git(repo, "rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}")
            .strip()
            .decode()
        )
        # Filter by author time, not Git's --since (committer time).
        raw = git(
            repo,
            "log",
            "-z",
            "--no-merges",
            "--no-color",
            "--no-notes",
            "--no-show-signature",
            "--format=" + LOG,
            ref,
            "--",
        )
        fields = raw.decode("utf-8", "replace").split("\0")
        if (len(fields) - 1) % 6:
            raise ValueError("Formato de git log no reconocido.")

        selected = []
        products.setdefault(label, [])
        for i in range(0, len(fields) - 1, 6):
            sha, ts, name, email, title, trailers = fields[i : i + 6]
            date = datetime.fromtimestamp(int(ts), timezone.utc)
            if date.year != args.year or date > now or sha in seen:
                continue
            seen.add(sha)
            contributors = [(name, email)] + re.findall(
                r"^(.+?)\s*<([^<>]+)>\s*$", trailers, re.MULTILINE
            )
            for person, address in contributors:
                key = address.strip().casefold()
                if key not in authors and not BOT.search(person + " " + key) and "@" not in person:
                    people.setdefault(key or person, person.strip())
            if email.casefold() not in authors or BOT.search(name + " " + email):
                continue
            match = KIND.match(title)
            mine[sha] = {
                "day": date.date().isoformat(),
                "title": title[:120],
                "kind": match[1].lower() if match else "otro",
                "signals": set(),
            }
            selected.append(sha)
        products[label].extend(selected)
        for sha, service in integrations(repo, selected):
            mine[sha]["signals"].add(service)

    report = {
        "year": args.year,
        "cutoff_utc": min(now.date().isoformat(), f"{args.year}-12-31"),
        "ref": args.ref,
        "commits": len(mine),
        "active_days": len({c["day"] for c in mine.values()}),
        "by_month": dict(sorted(Counter(c["day"][:7] for c in mine.values()).items())),
        "products": {},
        "warnings": warnings,
    }
    evidence = {}
    for label, shas in products.items():
        changes = [mine[sha] for sha in shas]
        hits = Counter(s for c in changes for s in sorted(c["signals"]))
        counts = {
            "commits": len(shas),
            "active_days": len({c["day"] for c in changes}),
            "commit_types": dict(Counter(c["kind"] for c in changes)),
        }
        for key, services in [("cloud_candidates", CLOUD), ("third_party_candidates", THIRD_PARTY)]:
            counts[key] = {n: v for n, v in hits.most_common() if n in services}
        report["products"][label] = counts
        # Reserve one example per service, even if a single provider dominates.
        covered, rows, titles = set(), [], set()
        for sha in sorted(shas, key=lambda s: (mine[s]["kind"] != "feat", not mine[s]["signals"])):
            c = mine[sha]
            if c["signals"] - covered or (len(titles) < args.top and c["title"] not in titles):
                rows.append(
                    {
                        "commit": sha[:12],
                        "day": c["day"],
                        "subject": c["title"],
                        "candidates": sorted(c["signals"]),
                    }
                )
                covered.update(c["signals"])
                titles.add(c["title"])
        evidence[label] = rows
    names = {name for name in people.values() if name}
    if len(people) != len(names):
        warnings.append("Hay identidades con nombre idéntico o vacío. Revisa los créditos.")
    return {"resumen": report, "evidencias": evidence, "equipo": sorted(names, key=str.casefold)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, action="append", metavar="PRODUCTO=RUTA")
    parser.add_argument("--author", required=True, action="append", metavar="EMAIL")
    parser.add_argument("--year", type=int, default=datetime.now(timezone.utc).year)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument(
        "--top", type=int, default=5, help="Ejemplos por producto más servicios sin cubrir"
    )
    parser.add_argument("--out", type=Path, help="Directorio nuevo, por defecto .wrapped/AÑO")
    args = parser.parse_args()
    if not 1970 <= args.year <= datetime.now(timezone.utc).year or args.top < 1:
        parser.error("Año fuera de rango o --top menor que 1.")
    if any("@" not in a or a.strip() != a for a in args.author):
        parser.error("Usa correos de autor exactos.")
    out = args.out or Path(".wrapped") / str(args.year)
    if out.exists():
        parser.error("El destino ya existe. Elige otro directorio con --out.")
    try:
        results = analyze(args)
        os.umask(0o077)
        out.mkdir(mode=0o700, parents=True)
        for name, content in results.items():
            with (out / (name + ".json")).open("x", encoding="utf-8") as f:
                json.dump(content, f, ensure_ascii=False, indent=2)
                f.write("\n")
    except subprocess.CalledProcessError as exc:
        parser.error(exc.stderr.decode("utf-8", "replace").strip() or "Error de Git.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{results['resumen']['commits']} commits. Revisa los tres JSON privados en {out}.")
    if not results["resumen"]["commits"]:
        print("Sin coincidencias. Comprueba los correos, el año y la referencia.")
    for warning in results["resumen"]["warnings"]:
        print(warning)


if __name__ == "__main__":
    main()
