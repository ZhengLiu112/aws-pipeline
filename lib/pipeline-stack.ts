import * as cdk from "aws-cdk-lib";
import * as apigateway from "aws-cdk-lib/aws-apigateway";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as lambdaEventSources from "aws-cdk-lib/aws-lambda-event-sources";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as s3n from "aws-cdk-lib/aws-s3-notifications";
import * as sqs from "aws-cdk-lib/aws-sqs";
import { Construct } from "constructs";

export class PipelineStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // S3 bucket: documents land here to trigger the pipeline.
    const bucket = new s3.Bucket(this, "Documents", {
      versioned: true,
      encryption: s3.BucketEncryption.S3_MANAGED,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // SQS queue between the parser and the processor. A dead-letter queue
    // catches messages that fail three processing attempts.
    const dlq = new sqs.Queue(this, "ProcessorDLQ", {
      retentionPeriod: cdk.Duration.days(14),
    });

    const processorQueue = new sqs.Queue(this, "ProcessorQueue", {
      visibilityTimeout: cdk.Duration.seconds(60),
      deadLetterQueue: { queue: dlq, maxReceiveCount: 3 },
    });

    // DynamoDB table: one item per document, doc_id as partition key.
    const table = new dynamodb.Table(this, "Results", {
      partitionKey: { name: "doc_id", type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      pointInTimeRecovery: true,
    });

    const commonEnv = { RESULTS_TABLE: table.tableName };

    // Lambda 1: parser — triggered by S3 PutObject.
    const parserFn = new lambda.Function(this, "Parser", {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: "handler.handler",
      code: lambda.Code.fromAsset("lambda/parser"),
      timeout: cdk.Duration.seconds(30),
      environment: { ...commonEnv, PROCESSOR_QUEUE_URL: processorQueue.queueUrl },
    });

    bucket.grantRead(parserFn);
    processorQueue.grantSendMessages(parserFn);
    bucket.addEventNotification(
      s3.EventType.OBJECT_CREATED,
      new s3n.LambdaDestination(parserFn),
    );

    // Lambda 2: processor — triggered by SQS, batch size 10.
    const processorFn = new lambda.Function(this, "Processor", {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: "handler.handler",
      code: lambda.Code.fromAsset("lambda/processor"),
      timeout: cdk.Duration.seconds(60),
      reservedConcurrentExecutions: 50,
      environment: commonEnv,
    });

    table.grantWriteData(processorFn);
    processorFn.addEventSource(
      new lambdaEventSources.SqsEventSource(processorQueue, { batchSize: 10 }),
    );

    // Lambda 3: query — API Gateway proxy.
    const queryFn = new lambda.Function(this, "Query", {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: "handler.handler",
      code: lambda.Code.fromAsset("lambda/query"),
      timeout: cdk.Duration.seconds(10),
      environment: commonEnv,
    });

    table.grantReadData(queryFn);

    const api = new apigateway.RestApi(this, "PipelineApi", {
      restApiName: "document-pipeline",
      defaultCorsPreflightOptions: {
        allowOrigins: apigateway.Cors.ALL_ORIGINS,
        allowMethods: ["GET"],
      },
    });

    const docs = api.root.addResource("documents");
    const doc  = docs.addResource("{doc_id}");
    const integration = new apigateway.LambdaIntegration(queryFn);
    docs.addMethod("GET", integration);
    doc.addMethod("GET",  integration);

    // Outputs so you can find the endpoints after cdk deploy.
    new cdk.CfnOutput(this, "BucketName",  { value: bucket.bucketName });
    new cdk.CfnOutput(this, "TableName",   { value: table.tableName });
    new cdk.CfnOutput(this, "ApiEndpoint", { value: api.url });
    new cdk.CfnOutput(this, "QueueUrl",    { value: processorQueue.queueUrl });
  }
}
