"""The built-in extensions of the spec renderer. Each module has the members of
`agent_harness.spec.extensions`. The loader reads them in this order, then the project folder."""

BUILTIN_MODULES = (
    "agent_harness.spec.blocks.code",
    "agent_harness.spec.blocks.inline_marks",
    "agent_harness.spec.blocks.telegram",
    "agent_harness.spec.blocks.device",
)
