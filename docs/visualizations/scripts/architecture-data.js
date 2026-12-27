"use strict";

// The explorer documents the local system. Keep the proposed architecture separate.
// A node can be reused in several views. Its placement belongs to the view.
// Classic scripts keep the diagram usable from file:// without a build or server.
const ARCHITECTURE = (() => {
  function component(title, caption, icon, detail, source = "", target = "", status = "") {
    return { title, caption, icon, detail, source, target, status };
  }

  const nodes = {
    jira: component("Jira", "Issues and comments", "ticket",
      "Four sample tickets include issue descriptions, status and discussion. The loader reads JSON files.",
      "tests/fixtures/jira/", "sources"),
    github: component("GitHub", "Pull requests", "branch",
      "Seven sample pull requests describe proposed changes and whether they merged. A merge alone cannot establish a rollout.",
      "tests/fixtures/github/", "sources"),
    system: component("Enterprise AI Investigation Agent", "Answers with sources", "network",
      "The platform prepares records for search, checks matching passages and returns an answer with sources.",
      "docs/PROJECT_CONTEXT.md", "platform"),
    team: component("Investigation team", "Asks questions and reviews source passages", "users",
      "For example, a lead can ask which change addressed PAY-1842 and follow up about production rollout.",
      "app/ui.py", "application"),
    provider: component("AI provider", "OpenAI or Gemini", "cloud",
      "The selected provider classifies each chat message with bounded conversation context. For investigations with verified passages, it also drafts an answer from those passages.",
      "app/models/factory.py", "generation"),
    input: component("Source records", "Jira and GitHub files", "file",
      "The local demo uses synthetic records. It does not fetch live Jira or GitHub data.",
      "tests/fixtures/", "sources"),
    loader: component("Fixture loader", "Checks the sample files", "file",
      "Validates all files before writing. Each artifact commits separately, so earlier records survive a later failure.",
      "scripts/ingest_fixtures.py"),
    ingest: component("Ingestion", "Normalizes each record", "import",
      "The orchestrator coordinates normalization, processing and persistence for one record at a time.",
      "app/ingestion/orchestrator.py", "ingestion"),
    connector: component("Connectors", "Jira and GitHub formats", "import",
      "Translate each source format into a shared artifact with its original identity and metadata.",
      "app/ingestion/connectors.py"),
    identity: component("Primary entity", "Assigns a stable identity", "fingerprint",
      "The orchestrator builds the primary entity in memory from its source and source ID.",
      "app/ingestion/orchestrator.py"),
    processing: component("Domain processing", "Extracts events and evidence", "layers",
      "The processor resolves references and extracts source-backed records before persistence.",
      "app/ingestion/processor.py", "domain"),
    persist: component("Persistence", "One transaction per record", "database",
      "Upserts the artifact, entities, events, evidence and any validated relationships together in PostgreSQL.",
      "app/ingestion/persistence.py"),
    artifact: component("Artifacts", "Normalized source records", "file",
      "An artifact preserves a source record and its metadata. Original content is used to recover cited passages.",
      "app/domain/models.py"),
    entities: component("Entities", "Issues and pull requests", "fingerprint",
      "PR numbers are scoped to repositories. A bare PR number in Jira does not uniquely identify a change.",
      "app/domain/services.py"),
    events: component("Events", "Recorded activity", "history",
      "Source-backed events capture activity such as a pull request being merged or closed.",
      "app/domain/services.py"),
    evidence: component("Evidence", "Text with source locations", "file",
      "An evidence record ties supporting text to the artifact it came from.",
      "app/domain/services.py"),
    relations: component("Relationships", "Jira and PR links", "network",
      "The 17 sample links include seven Jira references, seven PR URL mentions, two merged fixes and one discussion. Each retains the matching PR body text and offsets.",
      "app/ingestion/processor.py"),
    store: component("Knowledge store", "Originals and search indexes", "database",
      "PostgreSQL owns the records. Search references and graph projections are derived from them.",
      "app/storage/", "storage"),
    pg: component("PostgreSQL", "Authoritative records", "database",
      "Passage bodies are read from the canonical records. One identity links the same record across systems.",
      "app/storage/schema.py", "dataModel"),
    index: component("Indexing", "Prepares searchable text", "layers",
      "An explicit indexing command reads saved artifacts and evidence, then embeds and upserts passages.",
      "scripts/semantic_search.py", "embedding"),
    chunk: component("Passages", "Split by source section", "file",
      "Keep original offsets. Each input fits 512 tokens including context and special tokens, with a target overlap of 64 within a section.",
      "app/ingestion/chunking.py"),
    bge: component("BGE-small", "Local CPU embeddings", "chip",
      "BAAI/bge-small-en-v1.5 converts text into normalized 384-dimensional vectors. The search instruction is added only to queries.",
      "app/models/bge_embeddings.py"),
    qdrant: component("Qdrant", "Semantic search index", "vector",
      "Uses cosine similarity to find candidates. Points carry source references, offsets and hashes. PostgreSQL supplies the text.",
      "app/storage/qdrant.py"),
    projection: component("Graph replay", "Copies a saved snapshot", "import",
      "Replay runs after a successful database commit or as a separate command. It does not infer new relationships.",
      "app/storage/graph_projection.py", "", "optional"),
    graph: component("Neo4j", "One-hop graph lookup", "network",
      "Chat with Neo4j configured and the CLI with --graph follow one hop from Jira keys and scoped PRs. PostgreSQL confirms each directed link.",
      "app/storage/neo4j_repositories.py", "", "optional"),
    app: component("Chat application", "Questions and follow-ups", "chat",
      "The browser session keeps a temporary transcript. The API classifies each message and searches for fresh evidence only for investigations.",
      "app/ui.py", "application"),
    ui: component("Streamlit", "Temporary session chat", "chat",
      "Supporting evidence starts collapsed and appears only for cited replies. New chat clears session history.",
      "app/ui.py"),
    api: component("FastAPI", "POST /ask", "server",
      "Validates requests and routes the classification result to a direct reply or an investigation. GET /health reports process liveness.",
      "app/api.py", "application"),
    classifier: component("Classify message", "Uses recent conversation", "branch",
      "The model resolves investigation follow-ups using recent context. It replies directly to greetings, acknowledgements and capability questions, asks for clarification when needed and redirects unrelated requests to internal investigations. Earlier answers never serve as evidence.",
      "app/conversation.py"),
    retrieval: component("Evidence retrieval", "Finds and checks passages", "search",
      "Chat and CLI retrieval combine semantic matches with linked passages, verify text against PostgreSQL and remove duplicate copies within each source.",
      "app/retrieval.py", "retrieval"),
    verify: component("Passage checks", "Ownership, offsets and hashes", "check",
      "A stale or inconsistent reference fails verification. A valid reference does not guarantee that every generated claim is correct.",
      "app/retrieval.py"),
    generate: component("Answer generation", "Drafts a sourced response", "spark",
      "The model uses verified passages. With no passages, the application reports insufficient evidence without generating an answer.",
      "app/answering.py", "generation"),
    gateway: component("Provider gateway", "Selects one provider", "branch",
      "Configuration selects OpenAI by default or Gemini explicitly. Each request uses one configured provider.",
      "app/models/factory.py"),
    openai: component("OpenAI", "Default provider", "cloud",
      "Returns structured output through the OpenAI adapter.", "app/models/openai_gateway.py"),
    gemini: component("Gemini", "Alternative provider", "cloud",
      "Returns structured output through the Gemini adapter.", "app/models/gemini_gateway.py"),
    cite: component("Citation checks", "Resolves passage labels", "check",
      "The application maps labels to the supplied passages. It rejects unknown labels and answers claiming sufficient evidence without citations.",
      "app/answering.py"),
    result: component("Cited answer", "Supporting text and limits", "file",
      "For PAY-1842, PR #829 describes a safe retry after token refresh. The supplied records do not confirm a production rollout.",
      "tests/fixtures/github/PR-829.json"),
    browser: component("Browser", "Local user session", "users",
      "The browser connects to Streamlit. The UI process calls FastAPI.", ".streamlit/config.toml"),
    sync: component("Graph sync", "Manual replay command", "import",
      "The optional sync command reads PostgreSQL and rebuilds the Neo4j projection.",
      "scripts/sync_graph.py", "", "optional"),
    agent: component("LangGraph", "Coordinate investigations", "branch",
      "Proposed orchestration for multiple retrieval strategies.", "docs/PROJECT_CONTEXT.md"),
    bm25: component("BM25", "Search by keywords", "search",
      "Planned lexical search for exact names and identifiers.", "docs/PROJECT_CONTEXT.md"),
    traversal: component("Graph investigation", "Follow related entities", "network",
      "Future investigations could traverse beyond the current one-hop lookup.", "docs/GRAPH_PERSISTENCE.md"),
    hybrid: component("Hybrid retrieval", "Combine candidate lists", "layers",
      "A proposed way to combine evidence from multiple search strategies.", "docs/PROJECT_CONTEXT.md"),
    rerank: component("Reranking", "Prioritize evidence", "vector",
      "A future ranking stage could select the most useful passages before generation.", "docs/PROJECT_CONTEXT.md")
  };

  // Coordinates are grid slots. Fractional rows center a node between branches.
  // Edges carry a label, optional line style, and an optional routing hint.
  const views = {
    overview: {
      title: "System overview",
      summary: "Teams ask questions about engineering work and get answers linked to the original records.",
      positions: { jira: [0, 0], github: [0, 1], system: [1, 0.22], team: [2, 0.22], provider: [1, 1.22] },
      groups: [["Sample records", "jira", "github"]],
      edges: [
        ["jira", "system", "Issues", "", "upper"],
        ["github", "system", "Changes", "", "lower"],
        ["team", "system", "Questions", "", "upper"],
        ["system", "team", "Cited answers", "return", "lower"],
        ["system", "provider", "Question + evidence", "", "left"],
        ["provider", "system", "Draft answer", "return", "right"]
      ]
    },
    platform: {
      title: "Logical architecture",
      summary: "Records are prepared ahead of time. Only investigation messages trigger a fresh search.",
      positions: { ingest: [0, 0], processing: [1, 0], store: [2, 0], app: [0, 1], retrieval: [1, 1], generate: [2, 1] },
      groups: [["Prepare records", "ingest", "processing", "store"], ["Answer questions", "app", "retrieval", "generate"]],
      edges: [
        ["ingest", "processing", "Artifacts"], ["processing", "store", "Records"],
        ["store", "retrieval", "Search matches", "", "between"],
        ["app", "retrieval", "Investigation"], ["retrieval", "generate", "Passages"],
        ["generate", "app", "Answer with citations", "return", "below"]
      ]
    },
    sources: {
      title: "Source records",
      summary: "The demonstration reads supplied JSON files. Live source fetching is planned.",
      positions: { jira: [0, 0], github: [0, 1], loader: [1, 0.5], ingest: [2, 0.5] },
      edges: [["jira", "loader", "4 issues"], ["github", "loader", "7 pull requests"], ["loader", "ingest", "Valid records"]]
    },
    ingestion: {
      title: "Data ingestion",
      summary: "Each record receives a stable identity before its contents are processed and saved.",
      positions: { input: [0, 0], connector: [1, 0], identity: [2, 0], processing: [2, 1], persist: [1, 1], pg: [0, 1] },
      edges: [["input", "connector", "JSON"], ["connector", "identity", "Artifact"],
        ["identity", "processing", "Artifact + identity"], ["processing", "persist", "Results"], ["persist", "pg", "Commit"]]
    },
    domain: {
      title: "Domain processing",
      summary: "The processor links Jira tickets and PRs using explicit body text and merge status, then returns events and supporting text.",
      positions: { artifact: [0, 0], entities: [1, 0], relations: [2, 0], events: [0, 1], evidence: [1, 1] },
      edges: [["artifact", "entities", "References"], ["artifact", "events", "Activity"],
        ["artifact", "evidence", "Source text", "", "between"], ["entities", "relations", "Endpoints"]]
    },
    storage: {
      title: "Knowledge store",
      summary: "PostgreSQL holds the original records. The search index and optional graph are derived copies.",
      positions: { pg: [0, 0.5], index: [1, 0], qdrant: [2, 0], projection: [1, 1], graph: [2, 1] },
      edges: [["pg", "index", "Passages"], ["index", "qdrant", "Vectors"],
        ["pg", "projection", "Snapshot", "optional"], ["projection", "graph", "Nodes + links", "optional"]]
    },
    dataModel: {
      title: "Canonical data model",
      summary: "The links show how records relate conceptually. See the storage schema for database constraints.",
      positions: { artifact: [0, 0], entities: [1, 0], relations: [2, 0], events: [0, 1], evidence: [1, 1] },
      edges: [["artifact", "entities", "Identifies"], ["artifact", "events", "Records"],
        ["artifact", "evidence", "Supports", "", "between"], ["entities", "relations", "Endpoints"]]
    },
    embedding: {
      title: "Embedding and indexing",
      summary: "The indexing command turns passages into vectors while preserving references to the source text.",
      positions: { chunk: [0, 0], bge: [1, 0], qdrant: [2, 0] },
      edges: [["chunk", "bge", "Text inputs"], ["bge", "qdrant", "Vectors + IDs"]]
    },
    retrieval: {
      title: "Evidence retrieval",
      summary: "Semantic matches and linked records supply candidate passages. PostgreSQL verifies the source evidence.",
      positions: { bge: [0, 0], qdrant: [1, 0], pg: [0, 1], verify: [1, 1], generate: [2, 1], graph: [1, 2] },
      edges: [["bge", "qdrant", "Query vector"], ["qdrant", "verify", "Ranked references"],
        ["graph", "verify", "One-hop links", "optional"],
        ["pg", "verify", "Original text"], ["verify", "generate", "Checked text"]]
    },
    generation: {
      title: "Answer generation",
      summary: "One configured provider drafts the response. The application maps citations to supplied passages.",
      positions: { gateway: [0, 0.5], openai: [1, 0], gemini: [1, 1], cite: [2, 0.5] },
      edges: [["gateway", "openai", "Default"], ["gateway", "gemini", "If selected"],
        ["openai", "cite", "Draft"], ["gemini", "cite", "Draft"]]
    },
    application: {
      title: "Application and chat",
      summary: "Every valid message goes through classification. Direct replies skip retrieval and carry no citations.",
      positions: { ui: [0, 0], api: [1, 0], classifier: [2, 0], retrieval: [2, 1], generate: [1, 1] },
      edges: [["ui", "api", "POST /ask", "", "upper"], ["api", "ui", "Response", "return", "lower"],
        ["api", "classifier", "Message", "", "upper"], ["classifier", "api", "Direct reply", "return", "lower"],
        ["classifier", "retrieval", "Investigation"], ["retrieval", "generate", "Passages"],
        ["generate", "api", "Cited answer", "return"]]
    },
    flow: {
      title: "Investigation flow",
      summary: "Example question — Which change addressed PAY-1842, and was it deployed?",
      positions: { ui: [0, 0], api: [1, 0], classifier: [2, 0], retrieval: [2, 1], generate: [1, 1], cite: [0, 1], result: [0, 2] },
      edges: [["ui", "api", "1 · Question"], ["api", "classifier", "2 · Classify"],
        ["classifier", "retrieval", "3 · Investigation"], ["retrieval", "generate", "4 · Verified text"],
        ["generate", "cite", "5 · Draft"], ["cite", "result", "6 · Sources"]],
      note: "PR #829 describes the fix. The records do not confirm a production rollout."
    },
    deployment: {
      title: "Local deployment",
      summary: "The UI and API run on the host. Docker Compose runs the three data stores.",
      positions: { browser: [0, 0], ui: [1, 0], provider: [2, 0], api: [1, 1], graph: [0, 2], pg: [1, 2], qdrant: [2, 2], sync: [0, 3] },
      groups: [["Host applications", "ui", "api"], ["Docker Compose", "pg", "qdrant", "graph"]],
      edges: [["browser", "ui", "HTTP 8501"], ["ui", "api", "HTTP 8000"], ["api", "provider", "HTTPS"],
        ["api", "pg", "SQL 5432"], ["api", "qdrant", "REST 6333"], ["api", "graph", "One hop", "optional"],
        ["pg", "sync", "Snapshot", "optional"], ["sync", "graph", "Bolt 7687", "optional"]]
    },
    future: {
      title: "Future architecture",
      summary: "Proposed V1 investigation flow extending semantic search and one-hop graph retrieval.",
      planned: true,
      positions: { agent: [0, 1], retrieval: [1, 0], bm25: [1, 1], traversal: [1, 2], hybrid: [2, 1], rerank: [2, 2] },
      edges: [["agent", "retrieval", "By meaning"], ["agent", "bm25", "By keyword"],
        ["agent", "traversal", "By links"], ["retrieval", "hybrid", "Passages"],
        ["bm25", "hybrid", "Matches"], ["traversal", "hybrid", "Context"], ["hybrid", "rerank", "Candidates"]]
    }
  };
  return { nodes, views };
})();
