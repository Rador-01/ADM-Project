DROP TABLE IF EXISTS secrets;

CREATE TABLE secrets (
    id integer NOT NULL,
    secret text NOT NULL
) WITH (autovacuum_enabled = false);
