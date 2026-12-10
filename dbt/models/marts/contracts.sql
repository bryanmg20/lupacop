{{
    config(
        materialized = 'incremental',
        unique_key = 'record_id',
        incremental_strategy = 'merge',
        partition_by = {
            'field': 'signing_date',
            'data_type': 'date',
            'granularity': 'month'
        },
        cluster_by = ['department', 'entity_name', 'provider_document'],
        on_schema_change = 'append_new_columns'
    )
}}

{% if is_incremental() %}
    -- depends_on: {{ ref('stg_contracts') }}
    {% set max_ingested_date = '1970-01-01' %}
    {% set max_ingested_at = '1970-01-01 00:00:00.000000+00' %}
    {% if execute %}
        {% set watermark_query %}
            select
                format_date('%Y-%m-%d', date(coalesce(max(ingested_at), timestamp('1970-01-01 00:00:00+00')))) as max_date,
                format_timestamp('%Y-%m-%d %H:%M:%E6S+00', coalesce(max(ingested_at), timestamp('1970-01-01 00:00:00+00'))) as max_ts
            from {{ this }}
        {% endset %}
        {% set watermark_rows = run_query(watermark_query) %}
        {% if watermark_rows and watermark_rows.rows | length > 0 %}
            {% set max_ingested_date = watermark_rows.columns[0].values()[0] %}
            {% set max_ingested_at = watermark_rows.columns[1].values()[0] %}
        {% endif %}
    {% endif %}
{% endif %}

with
{% if is_incremental() %}
deduplicated as (
    select
        record_id,
        socrata_id,
        content_hash,
        ingested_at,
        run_id,
        payload
    from {{ source('raw', 'contracts') }}
    where date(ingested_at) >= date('{{ max_ingested_date }}')
      and ingested_at > timestamp('{{ max_ingested_at }}')
    qualify row_number() over (
        partition by record_id
        order by ingested_at desc, socrata_id desc
    ) = 1
),

staged_source as (
    {{ select_cleaned_contracts('deduplicated') }}
),
{% endif %}

staged as (
    select
        record_id,
        contract_id,
        process_id,
        contract_reference,
        main_category_code,
        process_url,

        -- Entity & geography
        entity_id,
        entity_nit,
        entity_name,
        entity_order,
        entity_branch,
        entity_sector,
        is_centralized_entity,
        department,
        city,

        -- Provider
        provider_id,
        provider_document,
        provider_document_type,
        provider_name,
        is_pyme,
        is_group,

        -- Contract details & text
        contract_state,
        contract_type,
        contracting_modality,
        modality_justification,
        resource_origin,
        expense_destination,
        contract_duration_raw,
        contract_object,
        process_description,

        -- Lifecycle dates
        signing_date,
        start_date,
        end_date,
        last_update_date,
        liquidation_start_date,
        liquidation_end_date,

        -- Financials & funding
        contract_value,
        paid_value,
        advance_payment_value,
        pending_payment_value,
        invoiced_value,
        amortized_value,
        pending_amortization_value,
        pending_execution_value,
        additional_days,
        pgn_budget_value,
        sgp_budget_value,
        sgr_budget_value,
        own_resources_value,
        local_own_resources_value,
        credit_resources_value,

        -- Analytical flags
        can_be_extended,
        allows_advance_payment,
        has_liquidation,
        has_environmental_obligation,
        has_post_consumer_obligations,
        has_reversion,
        is_post_conflict,
        uses_standard_documents,

        -- Audit metadata
        ingested_at,
        run_id
    {% if is_incremental() %}
    from staged_source
    {% else %}
    from {{ ref('stg_contracts') }}
    {% endif %}
    where signing_date is not null
),

enriched as (
    select
        *,

        -- Derived analytical columns
        extract(year from signing_date) as signing_year,
        date_trunc(signing_date, month) as signing_month,
        case
            when start_date is not null and end_date is not null and end_date >= start_date
                then date_diff(end_date, start_date, day)
            else null
        end as contract_duration_days,
        case
            when contract_value > 0 and paid_value is not null
                then round(safe_divide(paid_value, contract_value) * 100, 2)
            else null
        end as payment_progress_pct,

        -- Clean unified text ready for Phase 4 RAG embeddings
        nullif(
            trim(
                regexp_replace(
                    concat(
                        coalesce(entity_name, ''),
                        ' | ',
                        coalesce(department, ''),
                        ' | ',
                        coalesce(contract_type, ''),
                        ' | ',
                        coalesce(contract_object, ''),
                        case
                            when process_description is not null
                                and process_description != coalesce(contract_object, '')
                                then concat(' | ', process_description)
                            else ''
                        end
                    ),
                    r'\s+',
                    ' '
                )
            ),
            ''
        ) as search_text
    from staged
)

select * from enriched
