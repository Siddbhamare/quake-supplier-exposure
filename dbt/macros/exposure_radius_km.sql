{# Project assumption, not a standard. See SPEC.md. Rounded like the magnitudes USGS shows: 5.45 is an M5.5. #}
{% macro exposure_radius_km(magnitude) -%}
    case
        when round({{ magnitude }}, 1) >= 6.5 then 600
        when round({{ magnitude }}, 1) >= 5.5 then 300
        else 100
    end
{%- endmacro %}
