"""Hide the subheadings of selected sections from the navigation.

Pages list section anchors in their front matter, e.g. ``toc_hide_children: [options]``.
The headings keep their anchors, so links like ``#seconds-between-updates`` still work.
"""


def on_page_content(html, page, config, files):
    hidden = set(page.meta.get("toc_hide_children") or [])
    if not hidden:
        return html

    def prune(items):
        for item in items:
            if item.id in hidden:
                item.children = []
            else:
                prune(item.children)

    prune(page.toc.items)
    return html
