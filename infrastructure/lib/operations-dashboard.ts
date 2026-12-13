import { Duration } from "aws-cdk-lib";
import type { IHttpApi } from "aws-cdk-lib/aws-apigatewayv2";
import {
  AlarmWidget,
  Dashboard,
  GraphWidget,
  LogQueryVisualizationType,
  LogQueryWidget,
  TextWidget,
} from "aws-cdk-lib/aws-cloudwatch";
import type { IAlarm } from "aws-cdk-lib/aws-cloudwatch";
import type { IFunction } from "aws-cdk-lib/aws-lambda";
import type { ILogGroup } from "aws-cdk-lib/aws-logs";
import type { IQueue } from "aws-cdk-lib/aws-sqs";
import { Construct } from "constructs";

export interface OperationsDashboardProps {
  readonly matchDlqAlarm: IAlarm;
  readonly matchQueue: IQueue;
  readonly matchDlq: IQueue;
  readonly apiHandler: IFunction;
  readonly ingestProducer: IFunction;
  readonly matchConsumer: IFunction;
  readonly httpApi: IHttpApi;
  readonly apiLogGroup: ILogGroup;
  readonly producerLogGroup: ILogGroup;
  readonly matchLogGroup: ILogGroup;
  readonly dashboardName?: string;
}

const WIDGET_HEIGHT = 6;
const PERIOD = Duration.minutes(5);
const RANGE_HOURS = 8;

function logWidget(
  title: string,
  logGroupNames: string[],
  queryString: string,
  width = 12,
  view = LogQueryVisualizationType.TABLE,
): LogQueryWidget {
  return new LogQueryWidget({
    title: `${title} · últimas ${RANGE_HOURS} h`,
    logGroupNames,
    queryString,
    width,
    height: WIDGET_HEIGHT,
    view,
  });
}

export class OperationsDashboard extends Construct {
  readonly dashboard: Dashboard;

  constructor(scope: Construct, id: string, props: OperationsDashboardProps) {
    super(scope, id);

    const name = props.dashboardName ?? "RouteRisk-Operations";

    this.dashboard = new Dashboard(this, "Board", {
      dashboardName: name,
      defaultInterval: Duration.hours(RANGE_HOURS),
    });

    this.dashboard.addWidgets(
      new TextWidget({
        markdown: "## Estado operativo\nAlarma DLQ, colas SQS, errores de Lambdas y HTTP 5xx del API.",
        width: 24,
        height: 2,
      }),
    );

    this.dashboard.addWidgets(
      new AlarmWidget({
        title: "Alarma DLQ (≥1 mensaje visible)",
        alarm: props.matchDlqAlarm,
        width: 6,
        height: WIDGET_HEIGHT,
      }),
      new GraphWidget({
        title: "MatchQueue — profundidad y antigüedad",
        width: 9,
        height: WIDGET_HEIGHT,
        left: [
          props.matchQueue.metricApproximateNumberOfMessagesVisible(),
          props.matchQueue.metricApproximateAgeOfOldestMessage(),
        ],
        period: PERIOD,
      }),
      new GraphWidget({
        title: "Match DLQ — mensajes visibles (aprox.)",
        width: 9,
        height: WIDGET_HEIGHT,
        left: [props.matchDlq.metricApproximateNumberOfMessagesVisible()],
        period: PERIOD,
      }),
    );

    this.dashboard.addWidgets(
      new GraphWidget({
        title: "Errores Lambda",
        width: 12,
        height: WIDGET_HEIGHT,
        left: [
          props.apiHandler.metricErrors({ label: "ApiHandler" }),
          props.ingestProducer.metricErrors({ label: "IngestProducer" }),
          props.matchConsumer.metricErrors({ label: "MatchConsumer" }),
        ],
        period: PERIOD,
      }),
      new GraphWidget({
        title: "API HTTP 5xx",
        width: 12,
        height: WIDGET_HEIGHT,
        left: [props.httpApi.metricServerError()],
        period: PERIOD,
      }),
    );

    const apiLogs = [props.apiLogGroup.logGroupName];

    this.dashboard.addWidgets(
      new TextWidget({
        markdown:
          "## Ingesta y matching (API `/demo/ingest`)\n`fixture` vs `live` — duplicados y enlaces por modo; latencias p50 con número de muestras.",
        width: 24,
        height: 2,
      }),
    );

    this.dashboard.addWidgets(
      logWidget(
        "Eventos ingeridos / duplicados / enlaces por modo",
        apiLogs,
        [
          "fields @timestamp, event, mode, events_ingested, events_duplicate, links_created",
          "| filter event = 'ingest'",
          "| stats sum(events_ingested) as ingested, sum(events_duplicate) as duplicates, sum(links_created) as links by mode",
        ].join("\n"),
        12,
        LogQueryVisualizationType.BAR,
      ),
      logWidget(
        "Latencia p50 ingest / matching (muestras)",
        apiLogs,
        [
          "fields @timestamp, event, mode, ingest_ms, matching_ms",
          "| filter event = 'ingest'",
          "| stats pct(ingest_ms, 50) as p50_ingest_ms, pct(matching_ms, 50) as p50_matching_ms, count(*) as samples by mode",
        ].join("\n"),
      ),
    );

    const producerLogs = [props.producerLogGroup.logGroupName];
    const consumerLogs = [props.matchLogGroup.logGroupName];

    this.dashboard.addWidgets(
      new TextWidget({
        markdown:
          "## Flujo programado (Scheduler → SQS → consumer)\nPublicar ≠ evento persistido; fallos parciales de envío pueden no elevar `Lambda Errors`.",
        width: 24,
        height: 2,
      }),
    );

    this.dashboard.addWidgets(
      logWidget(
        "Productor `ingest_poll`",
        producerLogs,
        [
          "fields @timestamp, @message",
          "| filter @message like /\"event\":\"ingest_poll\"/",
          "| parse @message /\"published\":\\s*(?<published>\\d+)/",
          "| parse @message /\"skipped_existing_meta\":\\s*(?<skipped>\\d+)/",
          "| parse @message /\"send_failures\":\\s*(?<failures>\\d+)/",
          "| stats sum(published) as total_published, sum(skipped) as skipped_existing, sum(failures) as send_failures",
        ].join("\n"),
        12,
        LogQueryVisualizationType.BAR,
      ),
      logWidget(
        "Consumer `match_record` por estado",
        consumerLogs,
        [
          "fields @timestamp, @message",
          "| filter @message like /\"event\":\"match_record\"/",
          "| parse @message /\"status\":\\s*\"(?<status>[^\"]+)\"/",
          "| stats count(*) as records by status",
        ].join("\n"),
        6,
        LogQueryVisualizationType.PIE,
      ),
      logWidget(
        "Consumer fallos (`match_record_failed`)",
        consumerLogs,
        [
          "fields @timestamp, @message",
          "| filter @message like /\"event\":\"match_record_failed\"/",
          "| stats count(*) as failed_records",
        ].join("\n"),
        6,
      ),
    );

    this.dashboard.addWidgets(
      new TextWidget({
        markdown:
          "## Bedrock (`event=summary`)\nSolicitudes con/sin caché; latencia y tokens solo en éxitos **sin** caché. Intervalos sin logs = sin datos (no cero).",
        width: 24,
        height: 2,
      }),
    );

    this.dashboard.addWidgets(
      logWidget(
        "Resúmenes por caché",
        apiLogs,
        [
          "fields @timestamp, event, cache_hit",
          "| filter event = 'summary'",
          "| stats count(*) as requests by cache_hit",
        ].join("\n"),
        8,
        LogQueryVisualizationType.PIE,
      ),
      logWidget(
        "Latencia p50 y tokens (sin caché, éxitos)",
        apiLogs,
        [
          "fields @timestamp, event, cache_hit, latency_ms, input_tokens, output_tokens",
          "| filter event = 'summary' and cache_hit = 0",
          "| stats pct(latency_ms, 50) as p50_latency_ms, avg(input_tokens) as avg_input_tokens, avg(output_tokens) as avg_output_tokens, count(*) as samples",
        ].join("\n"),
        16,
      ),
    );
  }
}