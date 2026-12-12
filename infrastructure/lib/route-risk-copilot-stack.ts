import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from "aws-cdk-lib";
import { HttpApi, HttpMethod } from "aws-cdk-lib/aws-apigatewayv2";
import { HttpLambdaIntegration } from "aws-cdk-lib/aws-apigatewayv2-integrations";
import { Architecture, Code, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { LogGroup, RetentionDays } from "aws-cdk-lib/aws-logs";
import type { Construct } from "constructs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export class RouteRiskCopilotStack extends Stack {
  constructor(scope: Construct, id: string, props?: StackProps) {
    super(scope, id, props);

    const logGroup = new LogGroup(this, "ApiLogs", {
      retention: RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const apiHandler = new Function(this, "ApiHandler", {
      runtime: Runtime.PYTHON_3_12,
      architecture: Architecture.ARM_64,
      handler: "health.handler",
      code: Code.fromAsset(path.join(__dirname, "../../app/api")),
      memorySize: 128,
      timeout: Duration.seconds(5),
      logGroup,
    });

    const httpApi = new HttpApi(this, "HttpApi", {
      description: "RouteRisk Copilot public API (Phase 1: /health only)",
    });

    const integration = new HttpLambdaIntegration("ApiIntegration", apiHandler);

    httpApi.addRoutes({
      path: "/health",
      methods: [HttpMethod.GET],
      integration,
    });

    const healthUrl = `${httpApi.apiEndpoint}/health`;

    new CfnOutput(this, "ApiEndpoint", { value: httpApi.apiEndpoint });
    new CfnOutput(this, "HealthUrl", { value: healthUrl });
  }
}