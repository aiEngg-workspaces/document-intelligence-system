-- Documents and their searchable pieces. One Postgres does relational data, full text and vectors.
create extension if not exists vector;

-- Isolation comes first, because it is the first requirement. protect(table) tells Postgres to hide every row that belongs to
-- another company. A query that forgets its WHERE clause returns too little, never too much.
create function protect(t regclass) returns void language plpgsql as $$
begin
    execute format('alter table %s enable row level security', t);
    execute format('alter table %s force row level security', t);          -- the table's owner has to obey too
    execute format('create policy one_company on %s using (tenant_id = current_setting(''app.tenant_id'', true)) '
                   'with check (tenant_id = current_setting(''app.tenant_id'', true))', t);
end $$;
revoke all on function protect from public;

create table documents (
    id           uuid primary key default gen_random_uuid(),
    tenant_id    text        not null,
    name         text        not null,
    sha256       text        not null,                 -- the fingerprint of the file
    storage_key  text        not null,
    status       text        not null default 'uploading',
    pages        int         not null default 0,
    error        text        not null default '',
    created_at   timestamptz not null default now(),
    updated_at   timestamptz not null default now(),
    unique (tenant_id, sha256)                         -- the same file twice is one document
);
create index documents_list on documents (tenant_id, created_at desc);
select protect('documents');

create table chunks (
    id           bigserial primary key,
    tenant_id    text   not null,
    document_id  uuid   not null references documents (id) on delete cascade,
    chunker      text   not null default 'smart',      -- fixed | smart, so we can compare both
    ordinal      int    not null,
    page         int    not null,
    section      text   not null default '',
    text         text   not null,
    context      text   not null default '',
    embedding    vector({{EMBED_DIM}}) not null
);
create index chunks_document on chunks (document_id);
select protect('chunks');

-- A queue in one table. SKIP LOCKED lets many workers pull jobs without fighting over the same row.
create table jobs (
    id           bigserial primary key,
    tenant_id    text        not null,
    document_id  uuid        not null,
    attempt      int         not null default 0,       -- how many times a worker has picked it up
    visible_at   timestamptz not null default now(),   -- hidden while a worker holds it, or while we wait to retry
    receipt      text        not null default ''
);
create index jobs_next on jobs (visible_at);

-- The app signs in as this role. It owns nothing, so it cannot switch the protection off.
do $$ begin
    if exists (select from pg_roles where rolname = 'rds_iam') then  -- Aurora: no password at all, only IAM tokens
        create role docintel_app login;
        grant rds_iam to docintel_app;
        alter role docintel_app set idle_session_timeout = '60s';    -- let the database go to sleep
    else
        create role docintel_app login password 'app';
    end if;
exception when duplicate_object or unique_violation then null;       -- already there
end $$;
grant usage on schema public to docintel_app;
grant select, insert, update, delete on all tables in schema public to docintel_app;
grant usage on all sequences in schema public to docintel_app;
alter default privileges in schema public grant select, insert, update, delete on tables to docintel_app;
alter default privileges in schema public grant usage on sequences to docintel_app;
