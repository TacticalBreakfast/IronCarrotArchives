---
title: "Lab"
# Unlisted pages, reachable only by their link. Everything below applies to every
# page in this folder, so a new page needs nothing extra:
#   list: never  keeps it out of the sitemap, search, RSS and every page list
#   robots       tells search engines not to index it
# There is no /lab/ page (a 404), so one page's link doesn't give away the others.
# Don't add this folder to robots.txt or a menu: both are public, and robots.txt
# would also stop search engines from seeing the "don't index" tag.
# The source is still public on GitHub: nothing private goes here.
build:
  render: never
  list: never
cascade:
  build:
    list: never
  robots: "noindex, nofollow"
---
