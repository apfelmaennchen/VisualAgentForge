---
name: delegate_images
description: >-
  Hands the looking at images (photos, screenshots, scans) to the agent
  vaf_image_analyzer, which has a vision model. Load it when the user asks about
  an image.
version: "1.0.0"
tags: [delegation, images]
tools: [run_sub_agent]
agents: [vaf_image_analyzer]
---
# Images: `vaf_image_analyzer`

**When:** the user shares or names an image and asks what is on it, wants
text read from it, or a comparison.

**How:** `run_sub_agent` with `agent: "vaf_image_analyzer"`, the image file
names in `images`, and the question: what to look for and how to answer
("list the items with prices", "describe the damage").

**Back:** a description. Answer the user's question from it; say when the
image was unclear.
