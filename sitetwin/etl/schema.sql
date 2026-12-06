CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS datasets (
    id serial PRIMARY KEY,
    name text NOT NULL UNIQUE,
    source_url text NOT NULL,
    license text NOT NULL,
    fetched_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS districts (
    id integer PRIMARY KEY,
    name text NOT NULL UNIQUE,
    geom geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE IF NOT EXISTS cells (
    h3_index text PRIMARY KEY,
    district_id integer REFERENCES districts (id),
    geom geometry(Polygon, 4326) NOT NULL,
    residents double precision NOT NULL DEFAULT 0 CHECK (residents >= 0),
    dist_nearest_m double precision,
    has_stop_300m boolean NOT NULL DEFAULT false,
    has_commercial boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS buildings (
    id bigserial PRIMARY KEY,
    h3_index text REFERENCES cells (h3_index),
    dataset_id integer NOT NULL REFERENCES datasets (id),
    source_ref text NOT NULL,
    geom geometry(Geometry, 4326) NOT NULL CHECK (GeometryType(geom) IN ('POLYGON', 'POINT')),
    floors integer CHECK (floors > 0),
    footprint_m2 double precision CHECK (footprint_m2 >= 0),
    use_type text,
    units integer CHECK (units >= 0),
    residents_est double precision CHECK (residents_est >= 0),
    address text,
    UNIQUE (dataset_id, source_ref)
);

CREATE TABLE IF NOT EXISTS facilities (
    id bigserial PRIMARY KEY,
    h3_index text REFERENCES cells (h3_index),
    dataset_id integer NOT NULL REFERENCES datasets (id),
    source_ref text NOT NULL,
    category text NOT NULL CHECK (category IN ('pharmacy', 'transit_stop')),
    name text,
    address text,
    geom geometry(Point, 4326) NOT NULL,
    UNIQUE (dataset_id, source_ref)
);

CREATE INDEX IF NOT EXISTS districts_geom_idx ON districts USING gist (geom);
CREATE INDEX IF NOT EXISTS cells_geom_idx ON cells USING gist (geom);
CREATE INDEX IF NOT EXISTS buildings_geom_idx ON buildings USING gist (geom);
CREATE INDEX IF NOT EXISTS facilities_geom_idx ON facilities USING gist (geom);
CREATE INDEX IF NOT EXISTS facilities_category_idx ON facilities (category);
