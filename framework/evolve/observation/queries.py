SQL = """
CREATE VIEW IF NOT EXISTS spans AS SELECT
 json_extract(event,'$.step') AS step,
 json_extract(event,'$.request') AS request,
 json_extract(event,'$.kind') AS kind,
 json_extract(event,'$.begin_ns') AS begin_ns,
 json_extract(event,'$.end_ns') AS end_ns,
 json_extract(event,'$.clock') AS clock,
 json_extract(event,'$.source') AS source,
 json_extract(event,'$.lane') AS lane,
 json_extract(event,'$.value') AS value
FROM probes;

CREATE VIEW IF NOT EXISTS trials AS
SELECT begin_ns,end_ns,end_ns-begin_ns AS elapsed_ns,value AS cycle,clock AS execution,source AS plan
FROM spans WHERE kind=14;

CREATE VIEW IF NOT EXISTS request_trace AS
WITH arrivals AS (
 SELECT json_extract(event,'$.request') AS request,
        json_extract(event,'$.end_ns')-json_extract(event,'$.begin_ns') AS admit_ns,
        json_extract(event,'$.plan') AS plan
 FROM router WHERE json_extract(event,'$.event')=1
)
SELECT json_extract(event,'$.request') AS request, plan, admit_ns,
 json_extract(event,'$.begin_ns') AS begin_ns,
 json_extract(event,'$.end_ns') AS end_ns,
 NULLIF(json_extract(event,'$.first_ns'),0)-json_extract(event,'$.begin_ns') AS ttft_ns,
 json_extract(event,'$.reason') AS reason,
 json_extract(event,'$.input_count') AS input_count,
 json_extract(event,'$.output_count') AS output_count
FROM requests LEFT JOIN arrivals ON arrivals.request=json_extract(event,'$.request');

CREATE VIEW IF NOT EXISTS step_phases AS
WITH measures AS (
 SELECT step,
 SUM(end_ns-begin_ns) FILTER(WHERE kind=5) AS sse_ns,
 SUM(end_ns-begin_ns) FILTER(WHERE kind=6) AS offload_ns,
 SUM(end_ns-begin_ns) FILTER(WHERE kind=7) AS restore_ns,
 SUM(end_ns-begin_ns) FILTER(WHERE kind=9) AS launch_ns,
 SUM(end_ns-begin_ns) FILTER(WHERE kind=10) AS h2d_ns,
 SUM(end_ns-begin_ns) FILTER(WHERE kind=11) AS d2h_ns,
 coalesce(SUM(value) FILTER(WHERE kind=12 AND clock=1),SUM(value) FILTER(WHERE kind=12)) AS device_ns,
 coalesce(SUM(value) FILTER(WHERE kind=13 AND clock=1),SUM(value) FILTER(WHERE kind=13)) AS idle_ns
 FROM spans GROUP BY step
)
SELECT json_extract(event,'$.step') AS step,
 json_extract(event,'$.request') AS first_request,
 json_extract(event,'$.begin_ns') AS begin_ns,
 json_extract(event,'$.end_ns') AS end_ns,
 json_extract(event,'$.lane') AS lane,
 json_extract(event,'$.rows') AS rows,
 json_extract(event,'$.plan_ns') AS plan_ns,
 json_extract(event,'$.dispatch_ns') AS dispatch_ns,
 json_extract(event,'$.call_ns') AS call_ns,
 json_extract(event,'$.complete_ns') AS complete_ns,
 h2d_ns,launch_ns,device_ns,d2h_ns,sse_ns,offload_ns,restore_ns,idle_ns
FROM steps LEFT JOIN measures ON measures.step=json_extract(event,'$.step');
"""


def install(connection):
    for command in SQL.split(";"):
        if command.strip():
            connection.execute(command)
