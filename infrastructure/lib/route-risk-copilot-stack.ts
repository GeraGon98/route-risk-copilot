import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from "aws-cdk-lib";
import { CfnApp, CfnBranch } from "aws-cdk-lib/aws-amplify";
import { CorsHttpMethod, HttpApi, HttpMethod, CfnStage } from "aws-cdk-lib/aws-apigatewayv2";
import { HttpLambdaIntegration } from "aws-cdk-lib/aws-apigatewayv2-integrations";
import { Alarm, ComparisonOperator, TreatMissingData } from "aws-cdk-lib/aws-cloudwatch";
import { AttributeType, Billing, TableV2 } from "aws-cdk-lib/aws-dynamodb";
import { Effect, PolicyStatement, Role, ServicePrincipal } from "aws-cdk-lib/aws-iam";
import { Architecture, Code, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { SqsEventSource } from "aws-cdk-lib/aws-lambda-event-sources";
import { LogGroup, RetentionDays } from "aws-cdk-lib/aws-logs";
import { CfnQueryDefinition } from "aws-cdk-lib/aws-logs";
import * as scheduler from "aws-cdk-lib/aws-scheduler";
import { Queue } from "aws-cdk-lib/aws-sqs";
import type { Construct } from "constructs";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { OperationsDashboard } from "./operations-dashboard.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = path.join(__dirname, "../..");
const LAMBDA_BUNDLE = path.join(PROJECT_ROOT, "dist", "lambda_bundle");

const BEDROCK_MODEL_ID = process.env.BEDROCK_MODEL_ID?.trim() ?? "us.amazon.nova-micro-v1:0";
const BEDROCK_DAILY_INVOCATION_LIMIT = process.env.BEDROCK_DAILY_INVOCATION_LIMIT?.trim() ?? "40";
const BEDROCK_MAX_OUTPUT_TOKENS = process.env.BEDROCK_MAX_OUTPUT_TOKENS?.trim() ?? "1100";
const BEDROCK_RESOLUTION_MAX_TOKENS =
  process.env.BEDROCK_RESOLUTION_MAX_TOKENS?.trim() ?? "1800";

const USGS_QUERY_URL =
  "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&minmagnitude=4.5&limit=10&orderby=time";
const USGS_FEED_URL =
  "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson";
const INGEST_SCHEDULE_RATE_MINUTES = process.env.INGEST_SCHEDULE_RATE_MINUTES?.trim() ?? "30";
const INGEST_SCHEDULE_ENABLED = process.env.INGEST_SCHEDULE_ENABLED?.trim() !== "false";

export class RouteRiskCopilotStack extends Stack {
  constructor(scope: Construct, id: string, props?: StackProps) {
    super(scope, id, props);

    const corsAllowOrigin = process.env.CORS_ALLOW_ORIGIN?.trim() ?? "";

    const webApp = new CfnApp(this, "Web", {
      name: "route-risk-copilot-web",
      platform: "WEB",
      customRules: [
        {
          source: "/<*>",
          target: "/index.html",
          status: "404-200",
        },
      ],
    });

    new CfnBranch(this, "WebDemoBranch", {
      appId: webApp.attrAppId,
      branchName: "demo",
      enableAutoBuild: false,
      stage: "PRODUCTION",
    });

    const webUrl = `https://demo.${webApp.attrAppId}.amplifyapp.com`;
    const corsOrigins: string[] = [webUrl];
    if (corsAllowOrigin && !corsOrigins.includes(corsAllowOrigin)) {
      corsOrigins.push(corsAllowOrigin);
    }

    const logGroup = new LogGroup(this, "ApiLogs", {
      retention: RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const table = new TableV2(this, "RouteRiskTable", {
      partitionKey: { name: "PK", type: AttributeType.STRING },
      sortKey: { name: "SK", type: AttributeType.STRING },
      billing: Billing.onDemand(),
      removalPolicy: RemovalPolicy.DESTROY,
      timeToLiveAttribute: "ttl",
      globalSecondaryIndexes: [
        {
          indexName: "GSI1",
          partitionKey: { name: "GSI1PK", type: AttributeType.STRING },
          sortKey: { name: "GSI1SK", type: AttributeType.STRING },
        },
      ],
    });

    const lambdaAsset = fs.existsSync(LAMBDA_BUNDLE)
      ? LAMBDA_BUNDLE
      : PROJECT_ROOT;
    const apiHandler = new Function(this, "ApiHandler", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "app.api.router.handler",
      code: Code.fromAsset(lambdaAsset, {
        exclude:
          lambdaAsset === LAMBDA_BUNDLE
            ? []
            : [
                "infrastructure/**",
                "tests/**",
                "web/**",
                "docs/**",
                "scripts/phase2.py",
                "data/synthetic/**",
                ".github/**",
                ".pytest_cache/**",
                ".ruff_cache/**",
                "dist/**",
                "**/__pycache__/**",
                "**/*.pyc",
                ".env",
                ".env.*",
                "uv.lock",
                "README.md",
              ],
      }),
      memorySize: 256,
      timeout: Duration.seconds(25),
      logGroup,
      environment: {
        TABLE_NAME: table.tableName,
        USGS_QUERY_URL,
        MAX_LIVE_EVENTS: "5",
        TTL_DAYS: "30",
        BEDROCK_MODEL_ID,
        BEDROCK_DAILY_INVOCATION_LIMIT,
        BEDROCK_MAX_OUTPUT_TOKENS,
        BEDROCK_RESOLUTION_MAX_TOKENS,
        BEDROCK_READ_TIMEOUT_S: "30",
        BEDROCK_RESERVATION_SECONDS: "90",
      },
    });

    apiHandler.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: [
          "dynamodb:Query",
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
          "dynamodb:TransactWriteItems",
        ],
        resources: [table.tableArn, `${table.tableArn}/index/GSI1`],
      }),
    );

    apiHandler.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["logs:CreateLogStream", "logs:PutLogEvents"],
        resources: [logGroup.logGroupArn],
      }),
    );

    const matchDlq = new Queue(this, "MatchDlq", {
      retentionPeriod: Duration.days(14),
    });

    const matchQueue = new Queue(this, "MatchQueue", {
      visibilityTimeout: Duration.seconds(180),
      retentionPeriod: Duration.days(4),
      deadLetterQueue: {
        queue: matchDlq,
        maxReceiveCount: 5,
      },
    });

    const producerLogGroup = new LogGroup(this, "IngestProducerLogs", {
      retention: RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const matchLogGroup = new LogGroup(this, "MatchConsumerLogs", {
      retention: RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const ingestProducer = new Function(this, "IngestProducer", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "app.workers.ingest.handler",
      code: Code.fromAsset(lambdaAsset, {
        exclude:
          lambdaAsset === LAMBDA_BUNDLE
            ? []
            : [
                "infrastructure/**",
                "tests/**",
                "web/**",
                "docs/**",
                "scripts/phase2.py",
                "data/synthetic/**",
                ".github/**",
                ".pytest_cache/**",
                ".ruff_cache/**",
                "dist/**",
                "**/__pycache__/**",
                "**/*.pyc",
                ".env",
                ".env.*",
                "uv.lock",
                "README.md",
              ],
      }),
      memorySize: 256,
      timeout: Duration.seconds(60),
      logGroup: producerLogGroup,
      environment: {
        TABLE_NAME: table.tableName,
        INGEST_QUEUE_URL: matchQueue.queueUrl,
        USGS_FEED_URL,
        MAX_SCHEDULED_EVENTS: "20",
        USGS_TIMEOUT_SEC: "8",
        USGS_MAX_BYTES: "512000",
      },
    });

    ingestProducer.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["dynamodb:GetItem"],
        resources: [table.tableArn],
      }),
    );

    matchQueue.grantSendMessages(ingestProducer);

    ingestProducer.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["logs:CreateLogStream", "logs:PutLogEvents"],
        resources: [producerLogGroup.logGroupArn],
      }),
    );

    const matchConsumer = new Function(this, "MatchConsumer", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "app.workers.match.handler",
      code: Code.fromAsset(lambdaAsset, {
        exclude:
          lambdaAsset === LAMBDA_BUNDLE
            ? []
            : [
                "infrastructure/**",
                "tests/**",
                "web/**",
                "docs/**",
                "scripts/phase2.py",
                "data/synthetic/**",
                ".github/**",
                ".pytest_cache/**",
                ".ruff_cache/**",
                "dist/**",
                "**/__pycache__/**",
                "**/*.pyc",
                ".env",
                ".env.*",
                "uv.lock",
                "README.md",
              ],
      }),
      memorySize: 256,
      timeout: Duration.seconds(30),
      logGroup: matchLogGroup,
      environment: {
        TABLE_NAME: table.tableName,
        TTL_DAYS: "30",
      },
    });

    matchConsumer.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: [
          "dynamodb:Query",
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:TransactWriteItems",
        ],
        resources: [table.tableArn, `${table.tableArn}/index/GSI1`],
      }),
    );

    matchConsumer.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["logs:CreateLogStream", "logs:PutLogEvents"],
        resources: [matchLogGroup.logGroupArn],
      }),
    );

    matchConsumer.addEventSource(
      new SqsEventSource(matchQueue, {
        batchSize: 5,
        reportBatchItemFailures: true,
      }),
    );

    const ingestScheduleGroup = new scheduler.ScheduleGroup(this, "IngestScheduleGroup", {
      scheduleGroupName: "route-risk-ingest",
    });

    const schedulerRole = new Role(this, "IngestSchedulerRole", {
      assumedBy: new ServicePrincipal("scheduler.amazonaws.com"),
    });
    ingestProducer.grantInvoke(schedulerRole);

    const ingestScheduleName = "route-risk-ingest-poll";
    const ingestSchedule = new scheduler.CfnSchedule(this, "IngestPollSchedule", {
      name: ingestScheduleName,
      groupName: ingestScheduleGroup.scheduleGroupName,
      scheduleExpression: `rate(${INGEST_SCHEDULE_RATE_MINUTES} minutes)`,
      scheduleExpressionTimezone: "UTC",
      flexibleTimeWindow: { mode: "OFF" },
      state: INGEST_SCHEDULE_ENABLED ? "ENABLED" : "DISABLED",
      description: "Poll USGS 4.5+ feed and enqueue new events",
      target: {
        arn: ingestProducer.functionArn,
        roleArn: schedulerRole.roleArn,
        retryPolicy: {
          maximumRetryAttempts: 2,
          maximumEventAgeInSeconds: 300,
        },
      },
    });
    ingestSchedule.addResourceDependency(ingestScheduleGroup.node.defaultChild as scheduler.CfnScheduleGroup);

    const matchDlqAlarm = new Alarm(this, "MatchDlqAlarm", {
      alarmName: "RouteRisk-MatchDlq-Visible",
      metric: matchDlq.metricApproximateNumberOfMessagesVisible(),
      threshold: 1,
      evaluationPeriods: 1,
      comparisonOperator: ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: TreatMissingData.NOT_BREACHING,
      alarmDescription: "Match DLQ has at least one visible message (poison / invalid payload)",
    });

    new CfnQueryDefinition(this, "IngestPollMetricsQuery", {
      name: "RouteRiskIngestPollMetrics",
      logGroupNames: [producerLogGroup.logGroupName],
      queryString: [
        "fields @timestamp, published, skipped_existing_meta, send_failures, malformed_skipped, capped",
        "| filter event = 'ingest_poll'",
        "| sort @timestamp desc",
        "| limit 50",
      ].join(" "),
    });

    apiHandler.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
        resources: [
          `arn:aws:bedrock:${this.region}::foundation-model/amazon.nova-micro-v1:0`,
          "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-micro-v1:0",
          "arn:aws:bedrock:us-west-2::foundation-model/amazon.nova-micro-v1:0",
          `arn:aws:bedrock:${this.region}:${this.account}:inference-profile/us.amazon.nova-micro-v1:0`,
        ],
      }),
    );

    const httpApi = new HttpApi(this, "HttpApi", {
      description: "RouteRisk Copilot public API (Phase 3–4)",
      corsPreflight: {
        allowOrigins: corsOrigins,
        allowMethods: [CorsHttpMethod.GET, CorsHttpMethod.POST, CorsHttpMethod.OPTIONS],
        allowHeaders: ["content-type"],
      },
    });

    const defaultStage = httpApi.defaultStage?.node.defaultChild as CfnStage | undefined;
    if (defaultStage) {
      defaultStage.defaultRouteSettings = {
        throttlingBurstLimit: 10,
        throttlingRateLimit: 5,
      };
    }

    const integration = new HttpLambdaIntegration("ApiIntegration", apiHandler);

    const routes: Array<[string, HttpMethod[]]> = [
      ["/health", [HttpMethod.GET]],
      ["/shipments", [HttpMethod.GET]],
      ["/events", [HttpMethod.GET]],
      ["/events/{id}", [HttpMethod.GET]],
      ["/events/{id}/review", [HttpMethod.POST]],
      ["/events/{id}/summary", [HttpMethod.POST]],
      ["/events/{id}/resolutions/suggest", [HttpMethod.POST]],
      ["/events/{id}/decisions", [HttpMethod.POST]],
      ["/demo/ingest", [HttpMethod.POST]],
    ];

    for (const [routePath, methods] of routes) {
      httpApi.addRoutes({
        path: routePath,
        methods,
        integration,
      });
    }

    new CfnQueryDefinition(this, "SummaryMetricsQuery", {
      name: "RouteRiskSummaryMetrics",
      logGroupNames: [logGroup.logGroupName],
      queryString: [
        "fields @timestamp, event_id, cache_hit, model_id, latency_ms, input_tokens, output_tokens",
        "| filter event = 'summary'",
        "| sort @timestamp desc",
        "| limit 50",
      ].join(" "),
    });

    new CfnQueryDefinition(this, "IngestMetricsQuery", {
      name: "RouteRiskIngestMetrics",
      logGroupNames: [logGroup.logGroupName],
      queryString: [
        "fields @timestamp, request_id, mode, events_ingested, events_duplicate,",
        "links_created, ingest_ms, matching_ms",
        "| filter event = 'ingest'",
        "| sort @timestamp desc",
        "| limit 50",
      ].join(" "),
    });

    const healthUrl = `${httpApi.apiEndpoint}/health`;

    new CfnOutput(this, "ApiEndpoint", { value: httpApi.apiEndpoint! });
    new CfnOutput(this, "HealthUrl", { value: healthUrl });
    new CfnOutput(this, "TableName", { value: table.tableName });
    new CfnOutput(this, "AmplifyAppId", { value: webApp.attrAppId });
    new CfnOutput(this, "AmplifyBranch", { value: "demo" });
    new CfnOutput(this, "WebUrl", { value: webUrl });
    new CfnOutput(this, "MatchQueueUrl", { value: matchQueue.queueUrl });
    new CfnOutput(this, "MatchDlqUrl", { value: matchDlq.queueUrl });
    new CfnOutput(this, "IngestScheduleName", { value: ingestScheduleName });
    new CfnOutput(this, "IngestScheduleGroupName", { value: ingestScheduleGroup.scheduleGroupName });
    new CfnOutput(this, "IngestProducerLogGroup", { value: producerLogGroup.logGroupName });
    new CfnOutput(this, "MatchConsumerLogGroup", { value: matchLogGroup.logGroupName });

    const operationsDashboard = new OperationsDashboard(this, "OperationsDashboard", {
      matchDlqAlarm,
      matchQueue,
      matchDlq,
      apiHandler,
      ingestProducer,
      matchConsumer,
      httpApi,
      apiLogGroup: logGroup,
      producerLogGroup,
      matchLogGroup,
    });

    new CfnOutput(this, "OperationsDashboardName", {
      value: operationsDashboard.dashboard.dashboardName,
    });
  }
}