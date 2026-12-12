<div class="hero" markdown="1">

<div class="bust-wrap"><!--BUST--></div>

# Bentham

<p class="lead">A local, read-only dashboard for watching an AI coding agent from outside it: tool calls, files, processes, connections, token use, and alerts you can write yourself.</p>

<a class="btn btn-brand" href="quickstart/">Get started</a> <a class="btn btn-outline-secondary" href="overview/">What it is</a>

</div>

```sh
uvx bentham up      # enable the Claude Code hook and start the dashboard
```

Then run `uvx bentham check` to confirm it works, open `http://127.0.0.1:7777`, and restart Claude Code. `uvx bentham down` undoes it.

<div class="users row g-3 my-4" markdown="1">
<div class="col-md-4"><div class="card p-3"><h3>Watch</h3><p>Tool calls, files touched, processes, network connections and token use, from hooks, the transcript, <code>/proc</code> and OpenTelemetry. Stored in SQLite.</p></div></div>
<div class="col-md-4"><div class="card p-3"><h3>Search</h3><p>A query box, facets and charts over everything recorded. Export as JSON Lines or CSV.</p></div></div>
<div class="col-md-4"><div class="card p-3"><h3>Alert</h3><p>Built-in rules for secrets, risky commands and self-tampering, plus your own: tell me when an AI runs this command or edits that file.</p></div></div>
</div>

<p class="note">Bentham reports what its sources saw. It cannot block a call, and it cannot prove nothing else happened. See <a href="security/">Alerts, redaction and the guarantee</a>.</p>
