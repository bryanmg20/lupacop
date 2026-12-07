{% macro parse_secop_date(field) -%}
    coalesce(
        safe_cast(json_value(payload, '$.{{ field }}') as date),
        date(safe.parse_datetime('%Y-%m-%dT%H:%M:%E*S', json_value(payload, '$.{{ field }}')))
    )
{%- endmacro %}

{% macro parse_secop_numeric(field) -%}
    safe_cast(json_value(payload, '$.{{ field }}') as numeric)
{%- endmacro %}

{% macro parse_secop_int(field) -%}
    safe_cast(json_value(payload, '$.{{ field }}') as int64)
{%- endmacro %}

{% macro parse_secop_bool(field) -%}
    case lower(trim(json_value(payload, '$.{{ field }}')))
        when 'si' then true
        when 'sí' then true
        when 'no' then false
        else null
    end
{%- endmacro %}

{% macro clean_text(field, uppercase=true) -%}
    case
        when lower(trim(json_value(payload, '$.{{ field }}'))) in (
            '', 'no definido', 'sin descripcion', 'sin descripción', 'unspecified'
        )
            then null
        else
            {% if uppercase %}
            nullif(
                upper(
                    trim(
                        regexp_replace(
                            normalize(json_value(payload, '$.{{ field }}'), nfd),
                            r'\pM',
                            ''
                        ),
                        '*/+-.,;:[] '
                    )
                ),
                ''
            )
            {% else %}
            nullif(trim(json_value(payload, '$.{{ field }}')), '')
            {% endif %}
    end
{%- endmacro %}

{% macro clean_id(field) -%}
    case
        when lower(trim(json_value(payload, '$.{{ field }}'))) in (
            '', 'no definido', 'sin descripcion', 'sin descripción', 'unspecified'
        )
            then null
        else
            nullif(
                trim(
                    replace(json_value(payload, '$.{{ field }}'), '\u00a0', ' '),
                    '*/+-.,;:[]| '
                ),
                ''
            )
    end
{%- endmacro %}
