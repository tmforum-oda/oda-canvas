{{/*
The gateway configuration of an ExposedAPI, from component.apipolicy. The Component operator
copies the same fields into the ExposedAPIs it creates from a Component spec.
*/}}
{{- define "productcatalog.gatewayConfiguration" -}}
apiKeyVerification: {{ .Values.component.apipolicy.apiKeyVerification | toYaml | nindent 2 }}
rateLimit: {{ .Values.component.apipolicy.rateLimit | toYaml | nindent 2 }}
quota: {{ .Values.component.apipolicy.quota | toYaml | nindent 2 }}
OASValidation: {{ .Values.component.apipolicy.OASValidation | toYaml | nindent 2 }}
CORS: {{ .Values.component.apipolicy.CORS | toYaml | nindent 2 }}
template: "{{ .Values.component.apipolicy.template }}"
{{- end -}}
