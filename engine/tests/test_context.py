def test_run_context_defaults():
    from onolys_engine.context import RunContext

    ctx = RunContext(llm=object(), metrics=object(), request_id="r1")
    assert ctx.deadline is None and ctx.request_id == "r1"
