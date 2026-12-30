-- AgentFlow, schema v1. Initialize a NEW PostgreSQL 16 database.
-- LangGraph's own migrations will provision native checkpoint tables in
-- the separate langgraph schema during Part 2. Do not hand-create them here.
BEGIN;
CREATE SCHEMA langgraph;

CREATE TABLE public.workflows (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    request_key text NOT NULL UNIQUE CHECK (length(request_key) BETWEEN 1 AND 200),
    request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    user_input text NOT NULL CHECK (length(btrim(user_input)) > 0),
    input_context jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(input_context) = 'object'),
    plan jsonb CHECK (plan IS NULL OR jsonb_typeof(plan) = 'object'),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued','running','recovering','completed','failed','cancelled')),
    execution_epoch bigint NOT NULL DEFAULT 0 CHECK (execution_epoch >= 0),
    recovery_count integer NOT NULL DEFAULT 0 CHECK (recovery_count >= 0),
    event_cursor bigint NOT NULL DEFAULT 0 CHECK (event_cursor >= 0),
    result jsonb,
    error_code text,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz,
    CHECK (status <> 'completed' OR (result IS NOT NULL AND completed_at IS NOT NULL))
);
CREATE INDEX workflows_status_created_idx ON public.workflows (status, created_at DESC);

CREATE TABLE public.workflow_nodes (
    workflow_id uuid NOT NULL REFERENCES public.workflows(id) ON DELETE CASCADE,
    node_key text NOT NULL CHECK (length(node_key) BETWEEN 1 AND 200),
    agent text NOT NULL CHECK (agent IN ('planner','search','analysis','resume','evaluation')),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued','running','recovering','completed','failed','cancelled')),
    input_data jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(input_data) = 'object'),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts integer NOT NULL DEFAULT 4 CHECK (max_attempts BETWEEN 1 AND 20),
    next_retry_at timestamptz,
    lease_owner uuid,
    lease_until timestamptz,
    started_at timestamptz,
    completed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workflow_id, node_key),
    CHECK ((lease_owner IS NULL) = (lease_until IS NULL)),
    CHECK (status <> 'completed' OR completed_at IS NOT NULL)
);
CREATE INDEX workflow_nodes_recovery_idx
    ON public.workflow_nodes (lease_until) WHERE status = 'running';
CREATE INDEX workflow_nodes_retry_idx
    ON public.workflow_nodes (next_retry_at) WHERE status = 'recovering';

CREATE TABLE public.node_dependencies (
    workflow_id uuid NOT NULL,
    node_key text NOT NULL,
    depends_on text NOT NULL,
    PRIMARY KEY (workflow_id, node_key, depends_on),
    FOREIGN KEY (workflow_id, node_key) REFERENCES public.workflow_nodes(workflow_id, node_key) ON DELETE CASCADE,
    FOREIGN KEY (workflow_id, depends_on) REFERENCES public.workflow_nodes(workflow_id, node_key) ON DELETE CASCADE,
    CHECK (node_key <> depends_on)
);
CREATE INDEX node_dependencies_parent_idx ON public.node_dependencies (workflow_id, depends_on);

CREATE TABLE public.node_attempts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_id uuid NOT NULL,
    node_key text NOT NULL,
    attempt_no integer NOT NULL CHECK (attempt_no > 0),
    execution_epoch bigint NOT NULL CHECK (execution_epoch >= 0),
    worker_id text NOT NULL,
    status text NOT NULL DEFAULT 'running'
        CHECK (status IN ('running','completed','failed','interrupted','abandoned')),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    error_code text,
    error_message text,
    FOREIGN KEY (workflow_id, node_key) REFERENCES public.workflow_nodes(workflow_id, node_key) ON DELETE CASCADE,
    UNIQUE (workflow_id, node_key, attempt_no),
    CHECK (status = 'running' OR finished_at IS NOT NULL)
);

CREATE TABLE public.idempotency_keys (
    workflow_id uuid NOT NULL,
    operation_key text NOT NULL CHECK (length(operation_key) BETWEEN 1 AND 300),
    node_key text NOT NULL,
    request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    status text NOT NULL CHECK (status IN ('in_progress','succeeded','failed')),
    execution_epoch bigint NOT NULL CHECK (execution_epoch >= 0),
    owner_token uuid,
    lease_until timestamptz,
    response jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workflow_id, operation_key),
    UNIQUE (workflow_id, node_key, operation_key),
    FOREIGN KEY (workflow_id, node_key) REFERENCES public.workflow_nodes(workflow_id, node_key) ON DELETE CASCADE,
    CHECK (
        (status = 'in_progress' AND owner_token IS NOT NULL AND lease_until IS NOT NULL AND response IS NULL)
        OR (status = 'succeeded' AND owner_token IS NULL AND lease_until IS NULL AND response IS NOT NULL)
        OR (status = 'failed' AND owner_token IS NULL AND lease_until IS NULL AND response IS NULL)
    )
);
CREATE INDEX idempotency_lease_idx ON public.idempotency_keys (lease_until)
    WHERE status = 'in_progress';

-- Application-level durable node boundaries. Native LangGraph checkpoints
-- are separate, in langgraph.checkpoints after the library's setup step.
CREATE TABLE public.checkpoints (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workflow_id uuid NOT NULL,
    node_key text NOT NULL,
    operation_key text NOT NULL,
    execution_epoch bigint NOT NULL CHECK (execution_epoch >= 0),
    state jsonb NOT NULL CHECK (jsonb_typeof(state) = 'object'),
    graph_checkpoint_id text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workflow_id, node_key),
    FOREIGN KEY (workflow_id, node_key, operation_key)
        REFERENCES public.idempotency_keys(workflow_id, node_key, operation_key) ON DELETE CASCADE
);
CREATE INDEX checkpoints_workflow_idx ON public.checkpoints (workflow_id, id DESC);

CREATE TABLE public.agent_memories (
    workflow_id uuid NOT NULL REFERENCES public.workflows(id) ON DELETE CASCADE,
    agent text NOT NULL CHECK (agent IN ('planner','search','analysis','resume','evaluation')),
    memory_key text NOT NULL CHECK (length(memory_key) BETWEEN 1 AND 200),
    value jsonb NOT NULL,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workflow_id, agent, memory_key)
);

CREATE TABLE public.eval_metrics (
    attempt_id uuid PRIMARY KEY REFERENCES public.node_attempts(id) ON DELETE CASCADE,
    latency_ms bigint CHECK (latency_ms >= 0),
    prompt_tokens bigint CHECK (prompt_tokens >= 0),
    completion_tokens bigint CHECK (completion_tokens >= 0),
    total_tokens bigint GENERATED ALWAYS AS (prompt_tokens + completion_tokens) STORED,
    estimated_cost_usd numeric(16,8) CHECK (estimated_cost_usd >= 0),
    model_name text,
    model_price_version text,
    accuracy_score numeric(6,5) CHECK (accuracy_score BETWEEN 0 AND 1),
    sample_count integer CHECK (sample_count > 0),
    evaluation_details jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(evaluation_details) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (accuracy_score IS NULL OR sample_count IS NOT NULL)
);

-- Durable SSE event stream. Writers lock the workflow row and allocate
-- event_seq by incrementing workflows.event_cursor in the SAME transaction.
CREATE TABLE public.workflow_events (
    workflow_id uuid NOT NULL REFERENCES public.workflows(id) ON DELETE CASCADE,
    event_seq bigint NOT NULL CHECK (event_seq > 0),
    event_type text NOT NULL,
    node_key text,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (workflow_id, event_seq),
    FOREIGN KEY (workflow_id, node_key) REFERENCES public.workflow_nodes(workflow_id, node_key)
);

-- Transactional outbox. Broker delivery is at-least-once; consumer dedupe
-- and periodic reconciliation are required. published_at is not completion.
CREATE TABLE public.task_outbox (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workflow_id uuid NOT NULL REFERENCES public.workflows(id) ON DELETE CASCADE,
    dedupe_key text NOT NULL,
    task_name text NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    available_at timestamptz NOT NULL DEFAULT now(),
    delivery_attempts integer NOT NULL DEFAULT 0 CHECK (delivery_attempts >= 0),
    published_at timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workflow_id, dedupe_key)
);
CREATE INDEX task_outbox_pending_idx ON public.task_outbox (available_at, id)
    WHERE published_at IS NULL;

CREATE FUNCTION public.set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := clock_timestamp();
    RETURN NEW;
END;
$$;
CREATE TRIGGER workflows_updated BEFORE UPDATE ON public.workflows
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
CREATE TRIGGER workflow_nodes_updated BEFORE UPDATE ON public.workflow_nodes
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
CREATE TRIGGER idempotency_updated BEFORE UPDATE ON public.idempotency_keys
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
CREATE TRIGGER memories_updated BEFORE UPDATE ON public.agent_memories
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

COMMIT;
