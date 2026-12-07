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
    select
        -- Primary & foreign identifiers
        record_id,
        coalesce({{ clean_id('id_contrato') }}, record_id) as contract_id,
        {{ clean_id('proceso_de_compra') }} as process_id,
        {{ clean_text('referencia_del_contrato', uppercase=false) }} as contract_reference,
        {{ clean_id('codigo_de_categoria_principal') }} as main_category_code,
        {{ clean_id('codigo_entidad') }} as entity_id,
        {{ clean_id('nit_entidad') }} as entity_nit,
        {{ clean_id('codigo_proveedor') }} as provider_id,
        {{ clean_id('documento_proveedor') }} as provider_document,

        -- Entity & geography
        {{ clean_text('nombre_entidad') }} as entity_name,
        {{ clean_text('orden') }} as entity_order,
        {{ clean_text('rama') }} as entity_branch,
        {{ clean_text('sector') }} as entity_sector,
        case lower(trim(json_value(payload, '$.entidad_centralizada')))
            when 'centralizada' then true
            when 'descentralizada' then false
            else null
        end as is_centralized_entity,
        {{ clean_text('departamento') }} as department,
        {{ clean_text('ciudad') }} as city,
        {{ clean_text('localizaci_n', uppercase=false) }} as location_raw,

        -- Provider
        {{ clean_text('proveedor_adjudicado') }} as provider_name,
        {{ clean_text('tipodocproveedor') }} as provider_document_type,
        {{ parse_secop_bool('es_pyme') }} as is_pyme,
        {{ parse_secop_bool('es_grupo') }} as is_group,

        -- Contract classification & descriptive text (accents/casing preserved for RAG)
        {{ clean_text('estado_contrato') }} as contract_state,
        {{ clean_text('tipo_de_contrato') }} as contract_type,
        {{ clean_text('modalidad_de_contratacion') }} as contracting_modality,
        {{ clean_text('justificacion_modalidad_de', uppercase=false) }} as modality_justification,
        {{ clean_text('origen_de_los_recursos') }} as resource_origin,
        {{ clean_text('destino_gasto') }} as expense_destination,
        {{ clean_text('condiciones_de_entrega', uppercase=false) }} as delivery_conditions,
        {{ clean_text('duraci_n_del_contrato', uppercase=false) }} as contract_duration_raw,
        {{ clean_text('objeto_del_contrato', uppercase=false) }} as contract_object,
        {{ clean_text('descripcion_del_proceso', uppercase=false) }} as process_description,
        nullif(trim(json_value(payload, '$.urlproceso.url')), '') as process_url,
        {{ clean_text('direcci_n_de_ejecuci_n_del_contrato', uppercase=false) }} as execution_address,

        -- Contract lifecycle dates
        {{ parse_secop_date('fecha_de_firma') }} as signing_date,
        {{ parse_secop_date('fecha_de_inicio_del_contrato') }} as start_date,
        {{ parse_secop_date('fecha_de_fin_del_contrato') }} as end_date,
        {{ parse_secop_date('ultima_actualizacion') }} as last_update_date,
        {{ parse_secop_date('fecha_inicio_liquidacion') }} as liquidation_start_date,
        {{ parse_secop_date('fecha_fin_liquidacion') }} as liquidation_end_date,
        {{ parse_secop_date('fecha_de_notificaci_n_de_prorrogaci_n') }} as extension_notification_date,
        {{ parse_secop_date('fecha_inicio_obligaciones_posconsumo') }} as post_consumer_start_date,
        {{ parse_secop_date('fecha_fin_obligaciones_posconsumo') }} as post_consumer_end_date,
        {{ parse_secop_date('fecha_inicio_reversi_n') }} as reversion_start_date,
        {{ parse_secop_date('fecha_fin_reversi_n') }} as reversion_end_date,

        -- Contract monetary values & duration
        {{ parse_secop_numeric('valor_del_contrato') }} as contract_value,
        {{ parse_secop_numeric('valor_pagado') }} as paid_value,
        {{ parse_secop_numeric('valor_de_pago_adelantado') }} as advance_payment_value,
        {{ parse_secop_numeric('valor_pendiente_de_pago') }} as pending_payment_value,
        {{ parse_secop_numeric('valor_facturado') }} as invoiced_value,
        {{ parse_secop_numeric('valor_amortizado') }} as amortized_value,
        {{ parse_secop_numeric('valor_pendiente_de') }} as pending_amortization_value,
        {{ parse_secop_numeric('valor_pendiente_de_ejecucion') }} as pending_execution_value,
        {{ parse_secop_int('dias_adicionados') }} as additional_days,

        -- Funding & budget breakdown
        {{ parse_secop_numeric('presupuesto_general_de_la_nacion_pgn') }} as pgn_budget_value,
        {{ parse_secop_numeric('sistema_general_de_participaciones') }} as sgp_budget_value,
        {{ parse_secop_numeric('sistema_general_de_regal_as') }} as sgr_budget_value,
        {{ parse_secop_numeric('recursos_propios') }} as own_resources_value,
        {{ parse_secop_numeric('recursos_propios_alcald_as_gobernaciones_y_resguardos_ind_genas_') }} as local_own_resources_value,
        {{ parse_secop_numeric('recursos_de_credito') }} as credit_resources_value,
        {{ parse_secop_numeric('saldo_cdp') }} as cdp_balance_value,
        {{ parse_secop_numeric('saldo_vigencia') }} as validity_balance_value,

        -- Contract, policy & sustainability flags
        {{ parse_secop_bool('el_contrato_puede_ser_prorrogado') }} as can_be_extended,
        {{ parse_secop_bool('habilita_pago_adelantado') }} as allows_advance_payment,
        {{ parse_secop_bool('liquidaci_n') }} as has_liquidation,
        {{ parse_secop_bool('obligaci_n_ambiental') }} as has_environmental_obligation,
        {{ parse_secop_bool('obligaciones_postconsumo') }} as has_post_consumer_obligations,
        {{ parse_secop_bool('obligaciones_posconsumo') }} as has_post_consumer_obligations_alt,
        {{ parse_secop_bool('reversion') }} as has_reversion,
        {{ parse_secop_bool('espostconflicto') }} as is_post_conflict,
        {{ parse_secop_bool('documentos_tipo') }} as uses_standard_documents,
        {{ clean_text('descripcion_documentos_tipo', uppercase=false) }} as standard_documents_description,
        {{ clean_text('pilares_del_acuerdo', uppercase=false) }} as peace_agreement_pillars,
        {{ clean_text('puntos_del_acuerdo', uppercase=false) }} as peace_agreement_points,
        {{ parse_secop_bool('criterios_ambientales_en_la_evaluaci_n_de_las_ofertas') }} as has_environmental_evaluation_criteria,
        {{ parse_secop_bool('criterios_de_sostenibilidad_ambiental') }} as has_environmental_sustainability_criteria,
        {{ parse_secop_bool('obligaciones_contractuales_o_poscontractuales_a_nivel_ambiental') }} as has_environmental_contractual_obligations,
        {{ parse_secop_bool('requisitos_ambientales_en_las_especificaciones_t_cnicas') }} as has_environmental_technical_requirements,
        {{ parse_secop_bool('uso_de_etiquetado_ecol_gico') }} as uses_eco_labeling,

        -- Legal representative, officials & banking (retained in clean; excluded from public gold marts)
        {{ clean_text('nombre_representante_legal') }} as legal_rep_name,
        {{ clean_id('identificaci_n_representante_legal') }} as legal_rep_id,
        {{ clean_text('tipo_de_identificaci_n_representante_legal') }} as legal_rep_id_type,
        {{ clean_text('g_nero_representante_legal') }} as legal_rep_gender,
        {{ clean_text('nacionalidad_representante_legal') }} as legal_rep_nationality,
        {{ clean_text('domicilio_representante_legal', uppercase=false) }} as legal_rep_address,
        {{ clean_text('nombre_ordenador_del_gasto') }} as spending_officer_name,
        {{ clean_id('n_mero_de_documento_ordenador_del_gasto') }} as spending_officer_id,
        {{ clean_text('tipo_de_documento_ordenador_del_gasto') }} as spending_officer_id_type,
        {{ clean_text('nombre_ordenador_de_pago') }} as payment_officer_name,
        {{ clean_id('n_mero_de_documento_ordenador_de_pago') }} as payment_officer_id,
        {{ clean_text('tipo_de_documento_ordenador_de_pago') }} as payment_officer_id_type,
        {{ clean_text('nombre_supervisor') }} as supervisor_name,
        {{ clean_id('n_mero_de_documento_supervisor') }} as supervisor_id,
        {{ clean_text('tipo_de_documento_supervisor') }} as supervisor_id_type,
        {{ clean_text('nombre_del_banco') }} as bank_name,
        {{ clean_text('tipo_de_cuenta') }} as bank_account_type,
        {{ clean_id('n_mero_de_cuenta') }} as bank_account_number,

        -- Ingestion audit metadata
        socrata_id,
        content_hash,
        ingested_at,
        run_id
    from deduplicated
)

select * from cleaned
