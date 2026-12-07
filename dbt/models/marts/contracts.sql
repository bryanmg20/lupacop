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

with staged as (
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
    from {{ ref('stg_contracts') }}
    {% if is_incremental() %}
    where ingested_at > (
        select coalesce(max(ingested_at), timestamp('1970-01-01 00:00:00+00'))
        from {{ this }}
    )
    {% endif %}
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
