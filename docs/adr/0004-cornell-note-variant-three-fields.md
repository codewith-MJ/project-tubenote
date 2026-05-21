# Cornell Note Variant: 3-field Schema

전통 코넬노트(Cue / Notes / Summary) 대신 변형 3단을 채택한다: `transcript_distilled` ("영상이 말한 것"), `learner_questions` ("내가 궁금해한 것"), `learner_insights` ("내가 알게 된 것"). 코드 식별자는 영문 학습이론 어휘, UI 라벨은 한국어 1인칭 표현.

변경 이유: (1) 시스템 산출(영상 발화)과 학습자 사고(질문·통찰)를 데이터 모델 수준에서 분리하여 권한·자동 누적·UI 표현이 깔끔, (2) Q&A 기록이 `learner_questions`·`learner_insights`에 자연 누적되는 흐름과 일치, (3) 한 Note 단위 = Chapter 1개로 학습 단위와 일치. 전통 코넬의 `Cue/Notes/Summary`는 종이 노트 작성 흐름에 최적화된 명칭이라 본 도메인의 자동 누적·소스 분리 요구와 충돌한다.
