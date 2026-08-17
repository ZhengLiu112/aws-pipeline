# AWS Serverless Document Pipeline

An event-driven document processing pipeline built entirely on AWS serverless
services. A file upload to S3 triggers a cascade: parsing → NLP processing →
DynamoDB storage, with a REST API for retrieval. The whole stack is defined in
CDK and deploys with a single command.

```
S3 (upload)
  → Lambda: Parser      text extraction, S3 → SQS
  → SQS queue           decouples ingestion from processing
  → Lambda: Processor   entity extraction, SQS → DynamoDB
  → DynamoDB            persists results, pay-per-request billing

API Gateway → Lambda: Query    REST read endpoint
```

## Design choices

**SQS between the parser and processor.** Without the queue, a slow processor
would block ingestion and a burst of uploads could overwhelm the processing
Lambda. The queue absorbs spikes, and a dead-letter queue catches messages that
fail three times so nothing is silently dropped.

**DynamoDB pay-per-request.** The pipeline is idle most of the time between
document batches. A provisioned capacity table would waste money; on-demand
billing matches the actual usage shape.

**CDK for everything.** All IAM roles, event source mappings, queue policies,
and bucket notifications are generated from the CDK code — no manual console
clicks, no drift between environments. `cdk deploy` brings up the complete
stack in under three minutes.

**No shared state in Lambda.** Each handler reads its config from environment
variables set by CDK (queue URL, table name). Adding a second deployment
environment is just another CDK stack instantiation.

## Deploying

```bash
npm install
npm run build
cdk bootstrap    # once per account/region
cdk deploy
```

CDK prints the bucket name, API endpoint, and queue URL as outputs. Upload a
document to trigger the pipeline:

```bash
aws s3 cp my_paper.txt s3://<bucket-name>/
curl https://<api-endpoint>/documents
```

## Running the tests

No AWS credentials needed — all tests stub out boto3:

```bash
pip install -r requirements-dev.txt
pytest tests/
```

## Swapping in a real NLP model

`lambda/processor/handler.py` has an `extract_entities` function backed by
simple regexes so the Lambda has no ML dependency and cold starts stay fast.
Replace it with whatever you need:

```python
# spaCy (bundle the model as a Lambda layer)
import spacy
nlp = spacy.load("en_core_sci_sm")

def extract_entities(text):
    doc = nlp(text)
    return {"entity": [ent.text for ent in doc.ents]}
```

Nothing else in the pipeline changes.

## Layout

```
bin/app.ts            CDK app entry point
lib/pipeline-stack.ts CDK stack (S3, SQS, DLQ, DynamoDB, three Lambdas, API Gateway)
lambda/
  parser/handler.py   S3 event → text extraction → SQS
  processor/handler.py SQS event → entity extraction → DynamoDB
  query/handler.py    API Gateway → DynamoDB read
tests/test_handlers.py unit tests for all three handlers (stubbed boto3)
```
