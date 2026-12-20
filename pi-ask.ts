// Pi never asks before it does something. With "before every change" in Omaracle's settings, this has it ask there.
const READS = ["read", "grep", "find", "ls"]

export default function (pi) {
  pi.on("session_start", (_event, ctx) => ctx.ui.setStatus("omaracle", "asks"))
  pi.on("tool_call", async (event, ctx) => {
    if (READS.includes(event.toolName)) return
    const answer = await ctx.ui.input("omaracle", JSON.stringify({ tool: event.toolName, input: event.input }), { signal: ctx.signal })
    if (answer !== "yes") return { block: true, reason: answer || "The user said no to this." }
  })
}
