---
name: louisiana-digital-library
description: "Use to search the Louisiana Digital Library (LDL, louisianadigitallibrary.org) for digitized Louisiana photographs, maps, manuscripts and oral histories about a place, parish or historical topic."
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "louisianadigitallibrary.org Islandora search, object and datastream URL patterns (TN, OBJ, MODS); PID prefixes; member institution list in references/collections.md"
---

# Louisiana Digital Library (LDL) Skill

## About the LDL

The Louisiana Digital Library (LDL) is an online library of **400,000+ digital items** from
Louisiana archives, libraries, museums, and other repositories. It is managed by the
**Louisiana Digital Consortium** and built on the **Islandora** open-source digital library
platform (Fedora + Drupal + Solr). The platform is developed and hosted by **LSU Libraries**.

Content types include: photographs, maps, manuscript materials, books, oral histories,
newspapers, government documents, and more — documenting Louisiana's history and culture.

There are **25 contributing institutions** including public libraries, academic libraries,
museums, and archives from across Louisiana.

---

## How to Search the LDL

### Strategy 1: Web Search with Site Restriction (Primary Method)

Use the web search tool (`WebSearch` in Claude Code, `web_search` on claude.ai) with
`site:louisianadigitallibrary.org` to find items. This is the most
reliable method since the LDL does not expose a public REST API.

**Examples:**
```
web_search("site:louisianadigitallibrary.org {user's search terms}")
web_search("site:louisianadigitallibrary.org New Orleans jazz photographs")
web_search("site:louisianadigitallibrary.org Baton Rouge plantation")
web_search("site:louisianadigitallibrary.org {parish name} historical maps")
```

**Tips for effective queries:**
- Include specific place names (parishes, cities, bayous, plantations)
- Include time periods when relevant ("Civil War", "1920s", "antebellum")
- Include content types ("photographs", "maps", "manuscripts", "oral history")
- Include collection names if known
- Use proper names of people, buildings, events

### Strategy 2: Construct Direct Search URLs

You can construct search URLs for the user to visit directly:

```
https://louisianadigitallibrary.org/islandora/search/{URL-encoded-query}?type=dismax
```

**Pagination:** Append `&page={n}` (0-indexed) for additional pages of results.

**Examples:**
- `https://louisianadigitallibrary.org/islandora/search/New%20Orleans%20jazz?type=dismax`
- `https://louisianadigitallibrary.org/islandora/search/St.%20Charles%20Parish?type=dismax`
- `https://louisianadigitallibrary.org/islandora/search/Huey%20Long?type=dismax`

### Strategy 3: Fetch Item Pages

When you have a specific item URL from search results, use the fetch tool (`WebFetch` or
`web_fetch`) to retrieve the
page contents. Note: access may occasionally be blocked by SSL/robots.txt issues. If
`web_fetch` fails, provide the URL to the user so they can visit it directly.

---

## URL Patterns

Understanding the LDL's URL structure helps you construct links and interpret results:

| Resource        | URL Pattern                                                              |
|-----------------|--------------------------------------------------------------------------|
| **Search**      | `https://louisianadigitallibrary.org/islandora/search/{query}?type=dismax` |
| **Object/Item** | `https://louisianadigitallibrary.org/islandora/object/{PID}`             |
| **Collection**  | `https://louisianadigitallibrary.org/islandora/object/{PID}:collection`  |
| **Thumbnail**   | `https://louisianadigitallibrary.org/islandora/object/{PID}/datastream/TN` |
| **Full image**  | `https://louisianadigitallibrary.org/islandora/object/{PID}/datastream/OBJ` |
| **MODS metadata** | `https://louisianadigitallibrary.org/islandora/object/{PID}/datastream/MODS` |

**PID format:** PIDs look like `ebrpl-p15196coll2:834` or `lsu-moa-cwd:212`. The prefix
identifies the contributing institution and collection, and the number after the colon is
the item identifier.

**Common institution prefixes:**
- `lsu-` — LSU Libraries
- `ebrpl-` — East Baton Rouge Parish Library
- `uno-` — University of New Orleans
- `loyno-` — Loyola University New Orleans
- `fpoc-` — Free People of Color collections
- `nojh-` — New Orleans Jazz & Heritage
- `hnoc-` — Historic New Orleans Collection
- `mcm-` — McNeese State University
- `latech-` — Louisiana Tech University
- `nsu-` — Northwestern State University
- `subr-` — Southern University
- `ull-` — University of Louisiana at Lafayette
- `tulane-` — Tulane University

---

## Presenting Results to the User

When presenting LDL search results, include:

1. **Item title** — from the search result snippet or page title
2. **Direct link** — the full URL to the item on the LDL
3. **Description snippet** — any descriptive text from the search result
4. **Contributing institution** — inferred from the PID prefix when possible
5. **Search URL** — a constructed search link so the user can explore more results themselves

**Example response format:**

> I found several items in the Louisiana Digital Library related to your query:
>
> 1. **[Item Title]** — [Brief description from snippet]
>    - View: https://louisianadigitallibrary.org/islandora/object/{PID}
>    - Contributing institution: [Institution name]
>
> You can explore more results directly:
> https://louisianadigitallibrary.org/islandora/search/{query}?type=dismax

---

## Browsing Collections

The LDL organizes content into collections contributed by member institutions. To help
users browse:

- **All collections:** `https://louisianadigitallibrary.org/islandora/object/islandora%3Aroot`
- **Specific institution collections:** Search for the institution name with
  `site:louisianadigitallibrary.org {institution name} collection`

---

## Metadata Fields

Items in the LDL use **MODS (Metadata Object Description Schema)** for descriptive
metadata. Common fields you may encounter:

- **Title** — Name of the item
- **Creator/Contributor** — Person or organization that created the item
- **Date** — Date of creation or publication
- **Description/Abstract** — Descriptive text about the item
- **Subject** — Topic keywords or headings
- **Type** — Resource type (image, text, sound, etc.)
- **Format** — Physical or digital format
- **Rights** — Copyright and usage information
- **Contact Information** — Institution to contact for permissions/reproductions
- **Collection** — The collection the item belongs to
- **Identifier** — Unique identifier (PID)

---

## Important Notes

1. **Permissions:** The LDL is a service provider. Permission to publish/reproduce images
   must be requested from the **contributing institution**, not the LDL itself. Always note
   the "Contact Information" field on item pages.

2. **Access:** All LDL content is freely accessible online. No login is required to search
   or view items.

3. **Fetching limitations:** Direct programmatic access via `web_fetch` may fail due to
   SSL certificate or robots.txt issues. When this happens, provide constructed URLs for
   the user to visit in their browser.

4. **Content diversity:** The LDL contains materials from across Louisiana's history —
   photographs, maps, manuscripts, books, oral histories, newspapers, government documents,
   and more. Encourage users to try different search terms if initial results are sparse.

5. **Advanced search:** For complex queries, users can visit the LDL advanced search
   interface at: `https://louisianadigitallibrary.org/islandora/search`

---

## Reference

For more detailed information about LDL collections and institutions, read:
`references/collections.md`
