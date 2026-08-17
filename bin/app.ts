import * as cdk from "aws-cdk-lib";
import { PipelineStack } from "../lib/pipeline-stack";

const app = new cdk.App();
new PipelineStack(app, "DocumentPipelineStack", {
  description: "S3 → Lambda (parser) → SQS → Lambda (processor) → DynamoDB + API Gateway",
});
