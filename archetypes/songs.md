---
title: '{{ replace .File.ContentBaseName "-" " " | title }}'
date: {{ .Date }}
draft: false
source: ""
as performed by: ""
added by: ""
notes: ""
tags: []
---

{{ "{{< lyric verse >}}" }}
First verse line
Second verse line
{{ "{{< /lyric >}}" }}

{{ "{{< lyric chorus >}}" }}
Chorus line
Chorus line
{{ "{{< /lyric >}}" }}
