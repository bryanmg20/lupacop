{{
    config(
        materialized = 'view'
    )
}}

with deduplicated as (
    select
        record_id,
        socrata_id,
        content_hash,
        ingested_at,
        run_id,
        payload
    from {{ source('raw', 'contracts') }}
    qualify row_number() over (
        partition by record_id
        order by ingested_at desc, socrata_id desc
    ) = 1
),

cleaned as (
    {{ select_cleaned_contracts('deduplicated') }}
)

select * from cleaned
