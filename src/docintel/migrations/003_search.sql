-- Two ways to find a chunk: by exact words, and by meaning.
alter table chunks add column words tsvector
    generated always as (to_tsvector('english', context || ' ' || section || ' ' || text)) stored;
create index chunks_words   on chunks using gin (words);
create index chunks_meaning on chunks using hnsw (embedding vector_cosine_ops);

-- Links between documents: this amendment changes that contract, this policy replaces that one.
create table links (
    tenant_id  text not null,
    from_id    uuid not null references documents (id) on delete cascade,
    to_id      uuid not null references documents (id) on delete cascade,
    kind       text not null,                          -- amends | replaces | billed_under
    primary key (from_id, to_id, kind)
);
select protect('links');
alter table documents add column current boolean not null default true;       -- false once a newer version replaces it
