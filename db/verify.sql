-- Run against a freshly initialized database; leaves no fixture rows.
BEGIN;
DO $$
DECLARE
    wf uuid;
    owner uuid := gen_random_uuid();
    attempt uuid;
    h text := repeat('a', 64);
BEGIN
    IF to_regnamespace('langgraph') IS NULL THEN
        RAISE EXCEPTION 'Missing LangGraph schema';
    END IF;
    INSERT INTO public.workflows (request_key, request_hash, user_input)
    VALUES ('smoke-' || gen_random_uuid(), h, 'Infrastructure smoke test')
    RETURNING id INTO wf;
    INSERT INTO public.workflow_nodes (workflow_id, node_key, agent)
    VALUES (wf, 'planner', 'planner'), (wf, 'search', 'search');
    INSERT INTO public.node_dependencies (workflow_id, node_key, depends_on)
    VALUES (wf, 'search', 'planner');
    INSERT INTO public.node_attempts (workflow_id, node_key, attempt_no, execution_epoch, worker_id)
    VALUES (wf, 'planner', 1, 0, 'smoke-worker') RETURNING id INTO attempt;
    INSERT INTO public.idempotency_keys
        (workflow_id, operation_key, node_key, request_hash, status, execution_epoch, owner_token, lease_until)
    VALUES (wf, 'planner:v1', 'planner', h, 'in_progress', 0, owner, now() + interval '1 minute');
    UPDATE public.idempotency_keys
        SET status = 'succeeded', owner_token = NULL, lease_until = NULL, response = '{"ok":true}'
        WHERE workflow_id = wf AND operation_key = 'planner:v1';
    INSERT INTO public.checkpoints (workflow_id, node_key, operation_key, execution_epoch, state)
    VALUES (wf, 'planner', 'planner:v1', 0, '{"plan":"fixture"}');
    UPDATE public.workflow_nodes SET status = 'completed', completed_at = now()
        WHERE workflow_id = wf AND node_key = 'planner';
    UPDATE public.node_attempts SET status = 'completed', finished_at = now() WHERE id = attempt;
    INSERT INTO public.agent_memories (workflow_id, agent, memory_key, value)
    VALUES (wf, 'planner', 'plan', '{"ok":true}');
    INSERT INTO public.eval_metrics (attempt_id, latency_ms, prompt_tokens, completion_tokens)
    VALUES (attempt, 25, 100, 20);
    IF (SELECT total_tokens FROM public.eval_metrics WHERE attempt_id = attempt) <> 120 THEN
        RAISE EXCEPTION 'Incorrect generated token count';
    END IF;
    UPDATE public.workflows SET event_cursor = event_cursor + 1 WHERE id = wf;
    INSERT INTO public.workflow_events (workflow_id, event_seq, event_type, node_key)
    VALUES (wf, 1, 'node.completed', 'planner');
    INSERT INTO public.task_outbox (workflow_id, dedupe_key, task_name, payload)
    VALUES (wf, 'search:1', 'search', jsonb_build_object('workflow_id', wf));
    BEGIN
        INSERT INTO public.checkpoints (workflow_id, node_key, operation_key, execution_epoch, state)
        VALUES (wf, 'planner', 'planner:v1', 0, '{}');
        RAISE EXCEPTION 'Duplicate completed checkpoint was accepted';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;
    BEGIN
        INSERT INTO public.node_dependencies (workflow_id, node_key, depends_on)
        VALUES (wf, 'planner', 'planner');
        RAISE EXCEPTION 'Self-dependency was accepted';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
    BEGIN
        UPDATE public.workflows SET status = 'invented' WHERE id = wf;
        RAISE EXCEPTION 'Invalid status was accepted';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;
    RAISE NOTICE 'AgentFlow schema smoke checks passed.';
END;
$$;
ROLLBACK;
