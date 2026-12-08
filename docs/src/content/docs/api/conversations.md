---
title: "Phone conversations"
---

GET /conversations returns paginated phone threads. GET /conversations/{id}/messages returns the history. POST /conversations/{id}/messages accepts a JSON object containing body and sends a single reply to the contact already associated with that conversation. POST /conversations/{id}/bridge starts one manual staff callback for that thread.

POST /conversations/{id}/call-consent records a grant or withdrawal with the staff identity, time and method. A callback needs current call permission both before ringing staff and before transferring.
