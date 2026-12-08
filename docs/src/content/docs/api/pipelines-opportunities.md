---
title: "Pipelines and opportunities"
---

A pipeline contains ordered stages. An opportunity references its contact and current stage. The mobile pipeline board groups opportunities by stage, summarizes their values and refreshes after a stage change.

List pipelines, then request `/pipelines/{pipeline_id}/board`. The board accepts optional filters for assignee, stage, status and value range. To change the stage of one opportunity, update that opportunity and refresh its board. Reordering the list of pipelines is a separate operation.
