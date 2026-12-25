{# Project assumption, not a standard. See SPEC.md. #}
{% macro exposure_radius_km(magnitude) -%}
    case
        when {{ magnitude }} >= 6.5 then 600
        when {{ magnitude }} >= 5.5 then 300
        else 100
    end
{%- endmacro %}
