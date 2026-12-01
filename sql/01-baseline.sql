\set ON_ERROR_STOP on
\timing on
SELECT version();
SHOW shared_buffers;
SHOW work_mem;
SHOW max_parallel_workers_per_gather;
-- Pick one reproducible observed car gantry and its first day, outside measured query.
SELECT gantry_id AS sample_gantry, min(time_interval)::date AS sample_day
FROM m03a WHERE vehicle_type=31 GROUP BY gantry_id ORDER BY gantry_id LIMIT 1 \gset
\echo Q1 - single-table selective lookup and ordering
EXPLAIN (ANALYZE, BUFFERS)
SELECT time_interval,volume FROM m03a
WHERE gantry_id=:'sample_gantry' AND vehicle_type=31
AND time_interval>=:'sample_day'::date AND time_interval<:'sample_day'::date+1
ORDER BY time_interval;
\echo Q2 - upstream gantry traffic versus adjacent section speed, one day
EXPLAIN (ANALYZE, BUFFERS)
SELECT v.time_interval,s.gantry_from,s.gantry_to,v.vehicle_type,v.volume AS upstream_volume,s.mean_speed,s.volume AS section_volume
FROM m03a v JOIN m05a s ON (v.time_interval,v.gantry_id,v.vehicle_type)=(s.time_interval,s.gantry_from,s.vehicle_type)
WHERE v.time_interval>=:'sample_day'::date AND v.time_interval<:'sample_day'::date+1
AND s.volume>0 AND s.mean_speed>0 AND v.volume>=0;
\echo Q3 - low-speed interval ranking, passenger cars, all loaded dates
EXPLAIN (ANALYZE, BUFFERS)
SELECT s.gantry_from,s.gantry_to,count(*) AS observed_intervals,
       count(*) FILTER (WHERE s.mean_speed<60) AS low_speed_intervals,
       avg(v.volume) AS avg_upstream_volume
FROM m03a v JOIN m05a s ON (v.time_interval,v.gantry_id,v.vehicle_type)=(s.time_interval,s.gantry_from,s.vehicle_type)
WHERE v.vehicle_type=31 AND s.volume>0 AND s.mean_speed>0 AND v.volume>=0
GROUP BY s.gantry_from,s.gantry_to
ORDER BY low_speed_intervals DESC,s.gantry_from,s.gantry_to LIMIT 10;
