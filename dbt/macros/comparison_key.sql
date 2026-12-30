{#
    Everything that decides which distances a quake needs, in one text: its place, its radius, and a fingerprint of
    the distance formula, the site lists, and the SQL that reads and compares them. When any of it changes, the
    quake is compared again.
#}
{% macro comparison_key() -%}
    {%- set parts = [haversine_km('lat1', 'lon1', 'lat2', 'lon2')] -%}
    {%- if execute -%}
        {%- set sites = graph.nodes['model.quake_exposure.stg_sites'] -%}
        {%- for id in sites.depends_on.nodes + [sites.unique_id, 'model.quake_exposure.fct_quake_site_distance'] -%}
            {%- do parts.append(graph.nodes[id].checksum.checksum) -%}
        {%- endfor -%}
    {%- endif -%}
    event_id || ' ' || cast(latitude as varchar) || ' ' || cast(longitude as varchar) || ' '
        || cast({{ exposure_radius_km('magnitude') }} as varchar) || ' {{ local_md5(parts | join) }}'
{%- endmacro %}
