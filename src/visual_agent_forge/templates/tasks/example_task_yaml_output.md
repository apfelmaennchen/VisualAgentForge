---
name: "Deployment Generator"
output_format: "yaml"
input_variables:
  - "app_name"
output_schema:
  type: "object"
  properties:
    apiVersion: { type: "string" }
    kind: { type: "string" }
    metadata:
      type: "object"
      properties:
        name: { type: "string" }
  required: ["apiVersion", "kind", "metadata"]
---

Generate a Kubernetes deployment file in valid YAML for application {{ app_name }}.