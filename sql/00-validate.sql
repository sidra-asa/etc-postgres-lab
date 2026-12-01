SELECT 'm03a' AS dataset, count(*) AS rows, min(time_interval), max(time_interval) FROM m03a
UNION ALL SELECT 'm05a', count(*), min(time_interval), max(time_interval) FROM m05a;
DO $$
DECLARE n3 bigint; n5 bigint;
BEGIN
 SELECT count(*) INTO n3 FROM m03a;
 SELECT count(*) INTO n5 FROM m05a;
 IF n3 = 0 OR n5 = 0 OR greatest(n3,n5) <= 100000 THEN
   RAISE EXCEPTION 'Dataset acceptance failed: m03a=%, m05a=%', n3,n5;
 END IF;
 IF EXISTS (SELECT 1 FROM m03a GROUP BY time_interval,gantry_id,vehicle_type HAVING count(*)>1) THEN
   RAISE EXCEPTION 'M03A candidate key has duplicates; inspect before benchmarking';
 END IF;
 IF EXISTS (SELECT 1 FROM m05a GROUP BY time_interval,gantry_from,gantry_to,vehicle_type HAVING count(*)>1) THEN
   RAISE EXCEPTION 'M05A candidate key has duplicates; inspect before benchmarking';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM m03a v JOIN m05a s ON (v.time_interval,v.gantry_id,v.vehicle_type)=(s.time_interval,s.gantry_from,s.vehicle_type) WHERE s.volume>0 AND s.mean_speed>0 AND v.volume>=0) THEN
   RAISE EXCEPTION 'No eligible matching rows; inspect source data';
 END IF;
END $$;
SELECT count(*) FILTER (WHERE volume<0) AS negative_volume FROM m03a;
SELECT count(*) FILTER (WHERE volume<=0) AS nonpositive_volume,
       count(*) FILTER (WHERE mean_speed IS NULL OR mean_speed<=0) AS unavailable_speed FROM m05a;
SELECT tablename,indexname FROM pg_indexes WHERE schemaname='public' AND tablename IN ('m03a','m05a');
