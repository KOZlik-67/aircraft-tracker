CREATE TABLE IF NOT EXISTS countries (
    code varchar(2) PRIMARY KEY CHECK (code ~ '^[a-z]{2}$'),
    name text NOT NULL UNIQUE,
    south double precision NOT NULL,
    north double precision NOT NULL,
    west double precision NOT NULL,
    east double precision NOT NULL,
    observed_at timestamptz NOT NULL,
    CHECK (-90 <= south AND south < north AND north <= 90),
    CHECK (-180 <= west AND west < east AND east <= 180)
);

CREATE TABLE IF NOT EXISTS aeroplanes (
    icao24 varchar(6) PRIMARY KEY CHECK (icao24 ~ '^[0-9a-f]{6}$'),
    country_code varchar(2) NOT NULL REFERENCES countries(code),
    callsign text,
    origin_country text NOT NULL,
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    speed double precision CHECK (speed >= 0),
    baro_altitude double precision,
    on_ground boolean NOT NULL CHECK (on_ground = FALSE),
    time_position bigint,
    last_contact bigint NOT NULL,
    true_track double precision,
    vertical_rate double precision,
    sensors integer[],
    geo_altitude double precision,
    squawk text,
    spi boolean NOT NULL,
    position_source smallint NOT NULL,
    category smallint
);

CREATE INDEX IF NOT EXISTS aeroplanes_country_idx ON aeroplanes (country_code);
