-- What an operator needs: traces, a cache, rate limits and a spending limit.
create table traces (
    id          text primary key,
    tenant_id   text not null,
    user_id     text not null,
    name        text not null,
    question    text not null default '',
    body        jsonb not null,                        -- the spans
    ms          int not null,
    cost_usd    double precision not null default 0,
    created_at  timestamptz not null default now()
);
create index traces_recent on traces (tenant_id, created_at desc);
select protect('traces');

-- Answers we can reuse. library_version changes whenever the tenant's documents change, so old answers die by themselves.
create table answer_cache (
    id              bigserial primary key,
    tenant_id       text not null,
    strategy        text not null,
    library_version text not null,
    question        text not null,
    embedding       vector({{EMBED_DIM}}) not null,
    answer          jsonb not null,
    created_at      timestamptz not null default now()
);
create index answer_cache_key on answer_cache (tenant_id, strategy, library_version);
select protect('answer_cache');

-- Shared counters: no company data in here.
create table buckets (                                 -- one token bucket per user
    key         text primary key,
    tokens      double precision not null,
    updated_at  timestamptz not null default now()
);
create table spend (                                   -- model spend per day, for the budget stop
    day         date primary key,
    usd         double precision not null default 0
);
