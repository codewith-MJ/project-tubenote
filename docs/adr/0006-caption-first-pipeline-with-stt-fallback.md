# Caption-first Pipeline with STT Fallback

영상 인덱싱은 YouTube 자막이 존재하면 우선 사용하고, 없거나 자동생성 자막의 품질이 낮은 경우에만 faster-whisper STT를 폴백으로 실행한다. 수동 업로드 자막은 사람이 작성·교정한 결과라 STT보다 정확도가 높고, GPU 자원·시간·비용을 절약한다.

자막 분기는 두 단계로 한다: (1) `transcript_fetch` Stage에서 자막 유무·종류(manual / auto-generated) 확인, (2) 자동생성 자막은 한국어 정확도·문장 구분에 약점이 있으므로 품질 임계값 기반으로 폴백 여부 판단. STT는 비용이 큰 외부 워커(Modal.com)에서 실행되므로 IndexingJob Stage 단위로 격리하여 부분 실패 시 재시도 가능하게 한다.

## Considered Options

- 항상 STT 실행: 자막 있는 경우에도 GPU·시간 낭비, 정확도 오히려 하락
- 자동생성 자막 무조건 사용: 한국어 자동자막은 문장 구분·고유명사 인식 부정확 → 검색 품질 직접 손상
- 자막 없을 때만 STT: 자동생성 품질 문제 미해결
