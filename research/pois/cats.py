import duckdb, sys
con = duckdb.connect()
R = ["eastern-ok","maricopa-az","northern-ca","south-central-tx"]
src = "[" + ",".join(f"'data/reference/{r}/{r}-overture-pois.parquet'" for r in R) + "]"
con.sql(f"CREATE VIEW p AS SELECT categories.primary AS cat, categories.alternate AS alt, lower(coalesce(names.primary,'')) AS nm, confidence AS conf, * EXCLUDE (categories, names, confidence) FROM read_parquet({src}, filename=true)")
print(con.sql("DESCRIBE p").df().to_string())
print(con.sql("SELECT count(*) FROM p").fetchone())
civ = "('town_hall','city_hall','post_office','library','police_department','courthouse','community_center','fire_department','ambulance_and_ems_services','public_service_and_government','central_government_office','local_and_state_government_offices','government_services','fire_station','emergency_service','fire_protection_service')"
print(con.sql(f"SELECT cat, count(*) n FROM p WHERE cat IN {civ} GROUP BY 1 ORDER BY 2 DESC").df().to_string())
FIRE = r"(fire|vfd|v\.f\.d|bomberos|\besd\b|emergency services district|engine \d|station \d)"
print(con.sql(f"SELECT cat, count(*) n FROM p WHERE regexp_matches(nm, '{FIRE}') AND cat <> 'fire_department' GROUP BY 1 ORDER BY 2 DESC LIMIT 60").df().to_string())
