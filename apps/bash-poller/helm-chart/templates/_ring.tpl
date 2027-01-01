{{/* Shared by the Ring CronJobs and the sign-in pod: one image, one set of volumes */}}
{{- define "ring.container" -}}
image: "{{ .Values.ring.image.repository }}:{{ .Values.ring.image.tag }}"
imagePullPolicy: {{ .Values.ring.image.pullPolicy | default "IfNotPresent" | quote }}
envFrom:
{{- range .Values.ring.envFromSecretList }}
  - secretRef:
      name: {{ . | quote }}
{{- end }}
env:
- name: PYTHONUNBUFFERED
  value: "1"
- name: RING_LAT
  value: {{ .Values.ring.latitude | quote }}
- name: RING_LON
  value: {{ .Values.ring.longitude | quote }}
- name: RING_WEEKLY_KEEP
  value: {{ .Values.ring.weeklyKeep | quote }}
- name: MQTT_HOST
  value: {{ .Values.ring.mqtt.host | quote }}
- name: MQTT_USER
  valueFrom:
    secretKeyRef:
      name: {{ .Values.ring.mqtt.secret }}
      key: FRIGATE_MQTT_USER
- name: MQTT_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ .Values.ring.mqtt.secret }}
      key: FRIGATE_MQTT_PASSWORD
volumeMounts:
- name: media
  mountPath: /media
- name: data-volume
  mountPath: /mnt
{{- end }}

{{- define "ring.volumes" -}}
- name: media
  hostPath:
    path: {{ .Values.ring.hostPathMedia }}
    type: Directory
- name: data-volume
  hostPath:
    path: {{ .Values.ring.hostPathForData }}
    type: Directory
{{- end }}
