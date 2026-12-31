/*
 * Add this file to the existing dashboard:
 *   <script src="/static/tavily-research.js" defer></script>
 *
 * When an issue is opened, call:
 *   window.renderIssueResearch(issue.id, document.querySelector("#issue-research"));
 *
 * `issue.id` is the local SQLite id returned by GET /api/issues.
 */
(function () {
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  window.renderIssueResearch = async function (issueId, container, query = '') {
    if (!container) {
      console.warn("Tavily research: provide a container element.");
      return;
    }

    container.replaceChildren();
    const section = el("section", "tavily-research");
    const heading = el("h3", "", "Related reading");
    const description = el(
      "p",
      "",
      "Up to three sources that may help. They are leads, not a diagnosis."
    );
    const button = el("button", "tavily-research__button", "Find related sources");
    const output = el("div", "tavily-research__output");
    button.type = "button";

    button.addEventListener("click", async () => {
      button.disabled = true;
      button.textContent = "Searching…";
      output.replaceChildren(el("p", "", "Finding relevant sources…"));

      try {
        const response = await fetch(
          `/api/issues/${encodeURIComponent(issueId)}/research${query}`,
          { credentials: "same-origin" }
        );
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Research request failed.");

        output.replaceChildren();
        if (!data.configured) {
          output.append(el("p", "", data.message || "Tavily is not configured."));
          return;
        }

        const list = el("ul", "tavily-research__sources");
        (data.results || []).forEach((source) => {
          const item = el("li");
          const link = el("a", "", source.title || "Open source");
          link.href = source.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          item.append(link);
          if (source.content) item.append(el("p", "", source.content));
          list.append(item);
        });
        if (list.children.length) output.append(list);
        else output.append(el("p", "", "No relevant sources were returned."));

      } catch (error) {
        output.replaceChildren(el("p", "tavily-research__error", error.message));
      } finally {
        button.disabled = false;
        button.textContent = "Search again";
      }
    });

    section.append(heading, description, button, output);
    container.append(section);
  };
})();
