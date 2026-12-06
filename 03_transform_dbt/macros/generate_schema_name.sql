{#
    By default dbt names schemas (in BigQuery: datasets) "<main>_<custom>",
    for example "marts_staging". This macro makes them just "staging",
    "intermediate", "marts" and "config", which is easier to read in the
    BigQuery console.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
