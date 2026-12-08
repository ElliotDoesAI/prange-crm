---
title: "Phone number management"
---

GET /numbers lists owned numbers. GET /numbers/search takes a three-digit area_code and returns available numbers. POST /numbers takes a phone_number and submits an order. DELETE /numbers/{id} releases the selected number. The service reads provider credentials from its environment. These actions operate on a dedicated provider account.
