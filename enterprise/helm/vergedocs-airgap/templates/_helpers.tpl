{{/*
VergeDocs Airgap Helm Chart Helpers
© 2026 VergeDocs
*/}}

{{- define "vergedocs-airgap.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "vergedocs-airgap.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "vergedocs-airgap.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "vergedocs-airgap.labels" -}}
helm.sh/chart: {{ include "vergedocs-airgap.chart" . }}
{{ include "vergedocs-airgap.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: vergedocs-airgap
{{- end -}}

{{- define "vergedocs-airgap.selectorLabels" -}}
app.kubernetes.io/name: {{ include "vergedocs-airgap.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: extraction-engine
{{- end -}}

{{- define "vergedocs-airgap.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- default (include "vergedocs-airgap.fullname" .) .Values.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{- define "vergedocs-airgap.secretName" -}}
{{- if .Values.license.existingSecret -}}
{{- .Values.license.existingSecret -}}
{{- else if .Values.license.secretName -}}
{{- .Values.license.secretName -}}
{{- else -}}
{{- printf "%s-license" (include "vergedocs-airgap.fullname" .) -}}
{{- end -}}
{{- end -}}

{{- define "vergedocs-airgap.image" -}}
{{- $tag := default .Chart.AppVersion .Values.image.tag -}}
{{- if .Values.image.digest -}}
{{- printf "%s:%s@%s" .Values.image.repository $tag .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" .Values.image.repository $tag -}}
{{- end -}}
{{- end -}}
