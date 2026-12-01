CREATE TABLE m03a (
    time_interval timestamp NOT NULL,
    gantry_id text NOT NULL,
    direction text NOT NULL,
    vehicle_type smallint NOT NULL,
    volume integer NOT NULL
);
CREATE TABLE m05a (
    time_interval timestamp NOT NULL,
    gantry_from text NOT NULL,
    gantry_to text NOT NULL,
    vehicle_type smallint NOT NULL,
    mean_speed numeric,
    volume integer NOT NULL
);
-- No experimental indexes or PK constraints initially. Candidate key validation follows import.
