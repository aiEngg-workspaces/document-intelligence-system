-- Actions that wait for a person. The agent can only propose; this table is where proposals stop.
create table approvals (
    id          uuid primary key default gen_random_uuid(),
    tenant_id   text not null,
    kind        text not null,
    payload     jsonb not null,
    status      text not null default 'pending',       -- pending | approved | rejected
    asked_by    text not null,
    decided_by  text not null default '',
    created_at  timestamptz not null default now()
);
select protect('approvals');
-- Asking twice must not start two disputes: one waiting proposal for each invoice.
create unique index approvals_one_waiting on approvals (tenant_id, kind, (payload->>'invoice_number')) where status = 'pending';

-- Extracted fields as ordinary tables, so questions with "how many" and "how much" can use SQL instead of search.
-- security_invoker makes the views obey row-level security of whoever is asking.
create view invoices with (security_invoker = true) as
select d.id as document_id, d.name as document, d.supplier,
       e.data->>'invoice_number' as invoice_number, e.data->>'po_number' as po_number,
       case when e.data->>'invoice_date' ~ '^\d{4}-\d\d-\d\d$' then (e.data->>'invoice_date')::date end as invoice_date,
       case when e.data->>'due_date'     ~ '^\d{4}-\d\d-\d\d$' then (e.data->>'due_date')::date end     as due_date,
       (e.data->>'surcharge')::numeric as surcharge, (e.data->>'total')::numeric as total, d.status
from documents d join extractions e on e.document_id = d.id where d.doc_type = 'invoice';

create view invoice_lines with (security_invoker = true) as
select d.supplier, e.data->>'invoice_number' as invoice_number,
       case when e.data->>'invoice_date' ~ '^\d{4}-\d\d-\d\d$' then (e.data->>'invoice_date')::date end as invoice_date,
       l->>'description' as description,
       (l->>'quantity')::numeric as quantity, (l->>'unit_price')::numeric as unit_price, (l->>'amount')::numeric as amount
from documents d join extractions e on e.document_id = d.id, jsonb_array_elements(e.data->'lines') l
where d.doc_type = 'invoice';

create view contracts with (security_invoker = true) as
select d.id as document_id, d.name as document, d.supplier, e.data->>'effective_date' as effective_date,
       (e.data->>'term_months')::int as term_months, (e.data->>'termination_notice_days')::int as notice_days,
       (e.data->>'payment_days')::int as payment_days, (e.data->>'liability_cap_usd')::numeric as liability_cap_usd,
       e.data->>'governing_law' as governing_law
from documents d join extractions e on e.document_id = d.id where d.doc_type = 'contract';

-- A price is only right for a time. An amendment ends the old price and starts a new one, so every price says from when until when.
create view contract_prices with (security_invoker = true) as
with signed as (
    select d.tenant_id, d.supplier, p->>'item' as item, p->>'unit' as unit, (p->>'price_usd')::numeric as price,
           case when e.data->>'effective_date' ~ '^\d{4}-\d\d-\d\d$' then (e.data->>'effective_date')::date else '1900-01-01' end as valid_from
    from documents d join extractions e on e.document_id = d.id, jsonb_array_elements(e.data->'prices') p
    where d.doc_type = 'contract'
), changed as (
    select d.tenant_id, d.supplier, c->>'term' as term, (c->>'new')::numeric as price, (e.data->>'effective_date')::date as valid_from
    from documents d join extractions e on e.document_id = d.id, jsonb_array_elements(e.data->'changes') c
    where d.doc_type = 'amendment' and c->>'new' ~ '^\d+(\.\d+)?$' and e.data->>'effective_date' ~ '^\d{4}-\d\d-\d\d$'
), every_price as (
    select * from signed
    union all
    select s.tenant_id, s.supplier, s.item, s.unit, c.price, c.valid_from
    from signed s join changed c on (c.tenant_id, c.supplier) = (s.tenant_id, s.supplier) and s.item ilike c.term
)
select supplier, item, unit, price, valid_from,
       coalesce(lead(valid_from) over (partition by tenant_id, supplier, item order by valid_from), '9999-12-31') as valid_until
from every_price;

-- Queries written by a model run as this role. It can read these tables and do nothing else.
do $$ begin
    create role docintel_reader nologin;
exception when duplicate_object or unique_violation then null;
end $$;
grant usage on schema public to docintel_reader;
grant select on invoices, invoice_lines, contracts, contract_prices, documents, extractions to docintel_reader;
do $$ begin
    grant docintel_reader to docintel_app;
exception when unique_violation then null;
end $$;
