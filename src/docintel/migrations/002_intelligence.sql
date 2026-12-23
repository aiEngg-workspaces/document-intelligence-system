-- What we understood about each document: its type, its fields, and how sure we are.
alter table documents add column doc_type   text not null default 'other';
alter table documents add column supplier   text not null default '';
alter table documents add column title      text not null default '';

create table extractions (
    document_id  uuid primary key references documents (id) on delete cascade,
    tenant_id    text  not null,
    doc_type     text  not null,
    data         jsonb not null,                       -- the fields, in the shape of a Pydantic schema
    confidence   jsonb not null default '{}',          -- one number per field, 0 to 1
    issues       jsonb not null default '[]',          -- what the validation rules found
    reviewed_by  text  not null default '',
    updated_at   timestamptz not null default now()
);

select protect('extractions');
