import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from "aws-cdk-lib";
import { CfnApp, CfnBranch } from "aws-cdk-lib/aws-amplify";
import { CorsHttpMethod, HttpApi, HttpMethod, CfnStage } from "aws-cdk-lib/aws-apigatewayv2";
import { HttpLambdaIntegration } from "aws-cdk-lib/aws-apigatewayv2-integrations";
import { AttributeType, Billing, TableV2 } from "aws-cdk-lib/aws-dynamodb";
import { Architecture, Code, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { LogGroup, RetentionDays } from "aws-cdk-lib/aws-logs";
import { CfnQueryDefinition } from "aws-cdk-lib/aws-logs";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import type { Construct } from "constructs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = path.join(__dirname, "../..");

const USGS_QUERY_URL =
  "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&minmagnitude=4.5&limit=10&orderby=time";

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

    const apiHandler = new Function(this, "ApiHandler", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "app.api.router.handler",
      code: Code.fromAsset(PROJECT_ROOT, {
        exclude: [
          "infrastructure/**",
          "tests/**",
          "web/**",
          "docs/**",
          "scripts/phase2.py",
          "data/synthetic/**",
          ".github/**",
          ".pytest_cache/**",
          ".ruff_cache/**",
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
      ["/demo/ingest", [HttpMethod.POST]],
    ];

    for (const [routePath, methods] of routes) {
      httpApi.addRoutes({
        path: routePath,
        methods,
        integration,
      });
    }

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
  }
}