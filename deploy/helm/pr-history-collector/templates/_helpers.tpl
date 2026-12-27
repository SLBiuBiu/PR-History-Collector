{{- define "history.security" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  runAsGroup: 10001
  fsGroup: 10001
  fsGroupChangePolicy: OnRootMismatch
  seccompProfile:
    type: RuntimeDefault
{{- end }}

{{- define "history.container" -}}
securityContext:
  allowPrivilegeEscalation: false
  capabilities:
    drop: ["ALL"]
{{- end }}

{{- define "history.storage" -}}
- name: STORAGE_PROVIDER
  value: {{ .Values.storage.provider | quote }}
- name: AWS_REGION
  value: {{ .Values.storage.region | quote }}
- name: AWS_EC2_METADATA_DISABLED
  value: "true"
{{- if eq .Values.storage.provider "filesystem" }}
- name: DATA_DIR
  value: /history/private
{{- else if eq .Values.storage.provider "s3" }}
- name: S3_BUCKET
  value: {{ required "storage.bucket required" .Values.storage.bucket | quote }}
{{- else }}
{{- fail "Unsupported storage.provider" }}
{{- end }}
{{- end }}

{{- define "history.env" -}}
{{- range $key, $value := . }}
- name: {{ $key }}
  value: {{ $value | quote }}
{{- end }}
{{- end }}

{{- define "history.validate" -}}
{{- if not (regexMatch "^[a-zA-Z0-9][a-zA-Z0-9._:/@-]{0,511}$" .Values.image) }}{{ fail "Invalid image" }}{{ end }}
{{- range $key, $value := .Values.env }}
{{- if not (regexMatch "^(GITHUB_APP_ID|GITHUB_INSTALLATION_ID|SINCE_MONTHS|INGESTION_PROVIDER|KB_ID|KB_DATA_SOURCE_ID|SPEND_LIMIT_USD|MINER_BATCH_SIZE|MIN_SUPPORT|CONSOLIDATE_RULES|VECTOR_PROVIDER|AI_OUTPUT_USD_PER_MILLION|EMBEDDING_DIMENSIONS|(AI|EMBEDDING)_(PROVIDER|MODEL|BUDGET_USD|INPUT_USD_PER_MILLION)|(OPENAI|OLLAMA)_BASE_URL)$" $key) }}
{{- fail "Unsupported env key. Use existing Secrets for credentials." }}
{{- end }}
{{- if and (hasSuffix "_BASE_URL" $key) (not (regexMatch "^https://[A-Za-z0-9.:-]+(/[A-Za-z0-9._~/-]*)?$" (toString $value))) }}
{{- fail "Expected HTTPS model endpoint without credentials" }}
{{- end }}
{{- end }}
{{- range $key, $_ := .Values.portal.oidc }}
{{- if not (has $key (list "OIDC_ISSUER" "OIDC_CLIENT_ID" "OIDC_ADMIN_SUBJECTS" "OIDC_READER_SUBJECTS")) }}
{{- fail "Invalid OIDC setting" }}
{{- end }}
{{- end }}
{{- range $key := .Values.secretKeys }}
{{- if not (has $key (list "GITHUB_PRIVATE_KEY_PEM" "OPENAI_API_KEY" "PGVECTOR_DSN")) }}{{ fail "Invalid worker Secret key" }}{{ end }}
{{- if not (regexMatch "^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$" $.Values.existingSecret) }}{{ fail "Set existingSecret to a DNS label" }}{{ end }}
{{- end }}
{{- end }}
