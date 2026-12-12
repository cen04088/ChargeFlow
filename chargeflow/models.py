from django.db import models
from django.utils import timezone


class Highway(models.Model):
    code              = models.CharField(max_length=20, unique=True)
    name              = models.CharField(max_length=50)
    total_distance_km = models.FloatField(null=True, blank=True)
    # 화면 표기: 기점·종점과 방향 이름 (DOWN = 하행, UP = 상행)
    start_name        = models.CharField(max_length=20, blank=True)
    end_name          = models.CharField(max_length=20, blank=True)
    down_label        = models.CharField(max_length=20, blank=True)
    up_label          = models.CharField(max_length=20, blank=True)
    sort_order        = models.PositiveSmallIntegerField(default=100)
    created_at        = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '고속도로'
        verbose_name_plural = '고속도로 목록'

    def __str__(self):
        return self.name


class HighwayNode(models.Model):
    NODE_TYPE_CHOICES = [('IC', 'IC (나들목)'), ('RA', 'RA (휴게소)')]
    DIRECTION_CHOICES = [('UP', '상행'), ('DOWN', '하행')]

    highway                = models.ForeignKey(Highway, on_delete=models.CASCADE, related_name='nodes')
    node_type              = models.CharField(max_length=2, choices=NODE_TYPE_CHOICES)
    direction              = models.CharField(max_length=4, choices=DIRECTION_CHOICES)
    sequence               = models.PositiveIntegerField()
    name                   = models.CharField(max_length=100)
    latitude               = models.DecimalField(max_digits=9, decimal_places=6)
    longitude              = models.DecimalField(max_digits=9, decimal_places=6)
    distance_from_start_km = models.FloatField()
    is_active              = models.BooleanField(default=True)

    # RA 전용: 직전/직후 IC (set_ra_ics 커맨드로 설정)
    prev_ic = models.ForeignKey(
        'self', null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='prev_for_ra',
        limit_choices_to={'node_type': 'IC'},
    )
    next_ic = models.ForeignKey(
        'self', null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='next_for_ra',
        limit_choices_to={'node_type': 'IC'},
    )

    class Meta:
        verbose_name        = '고속도로 노드'
        verbose_name_plural = '고속도로 노드 목록'
        unique_together     = ('highway', 'direction', 'sequence')
        ordering            = ['highway', 'direction', 'sequence']

    def __str__(self):
        return f'[{self.highway.code}/{self.direction}] {self.sequence}. {self.name} ({self.node_type})'


class ChargingStation(models.Model):
    PLACE_TYPE_CHOICES = [
        ('mart',        '대형 마트'),
        ('gas_station', '주유소'),
        ('hotel',       '호텔/모텔'),
        ('public',      '공공기관'),
        ('etc',         '기타'),
    ]
    CONNECTOR_CHOICES = [
        ('dc_combo',     'DC콤보'),
        ('ac3',          'AC3상'),
        ('dc_chademo',   'DC차데모'),
        ('dc_ac_combo',  'DC콤보+AC3상 겸용'),
    ]

    name          = models.CharField(max_length=100)
    address       = models.CharField(max_length=200, blank=True)
    latitude      = models.DecimalField(max_digits=9, decimal_places=6)
    longitude     = models.DecimalField(max_digits=9, decimal_places=6)
    place_type    = models.CharField(max_length=20, choices=PLACE_TYPE_CHOICES, default='etc')
    charger_count = models.PositiveSmallIntegerField(default=1)
    power_kw      = models.PositiveSmallIntegerField(null=True, blank=True)
    connector_type = models.CharField(max_length=20, choices=CONNECTOR_CHOICES, blank=True)
    # 환경부 chgerType에서 정리한 커넥터 목록 (콤마 구분: combo, chademo, ac3, nacs)
    connectors     = models.CharField(max_length=40, blank=True)
    operator      = models.CharField(max_length=50, blank=True)
    open_hours    = models.CharField(max_length=50, blank=True)
    is_verified   = models.BooleanField(default=False)
    source_api_id   = models.CharField(max_length=50, unique=True, null=True, blank=True)
    kakao_place_id  = models.CharField(max_length=20, null=True, blank=True)  # 카카오 Place ID
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = '충전소'
        verbose_name_plural = '충전소 목록'

    def __str__(self):
        return f'{self.name} ({self.get_place_type_display()})'


class NodeStationMapping(models.Model):
    ic_node        = models.ForeignKey(
        HighwayNode, on_delete=models.CASCADE,
        related_name='nearby_stations',
        limit_choices_to={'node_type': 'IC'},
    )
    station        = models.ForeignKey(
        ChargingStation, on_delete=models.CASCADE,
        related_name='ic_mappings',
    )
    distance_km    = models.FloatField()
    drive_minutes  = models.PositiveSmallIntegerField()
    route_memo     = models.TextField(blank=True)
    is_recommended = models.BooleanField(default=True)
    # 길찾기 API 대신 직선거리로 추정한 값이면 True (신규 노선 자동 구축분)
    is_estimated   = models.BooleanField(default=False)

    class Meta:
        verbose_name        = 'IC-충전소 매핑'
        verbose_name_plural = 'IC-충전소 매핑 목록'
        unique_together     = ('ic_node', 'station')
        ordering            = ['drive_minutes', 'distance_km']

    def __str__(self):
        return f'{self.ic_node.name} → {self.station.name} ({self.drive_minutes}분)'


class HighwayNodeCharger(models.Model):
    """휴게소(RA) ↔ 환경부 충전소 statId 매핑"""

    ra_node     = models.ForeignKey(
        HighwayNode, on_delete=models.CASCADE,
        related_name='chargers',
        limit_choices_to={'node_type': 'RA'},
    )
    stat_id     = models.CharField(max_length=20)
    stat_name   = models.CharField(max_length=100)
    charger_cnt = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name        = '휴게소 충전기 매핑'
        verbose_name_plural = '휴게소 충전기 매핑 목록'
        unique_together     = ('ra_node', 'stat_id')

    def __str__(self):
        return f'{self.ra_node.name} → {self.stat_name} ({self.stat_id})'


STAT_CHOICES = [
    ('1', '통신이상'), ('2', '충전가능'), ('3', '충전중'),
    ('4', '운영중지'), ('5', '점검중'),   ('9', '상태미확인'),
]


class ChargerState(models.Model):
    """환경부 충전기(statId+chgerId)별 최신 상태 스냅샷.

    상하행 공용 휴게소는 같은 statId를 두 RA가 공유하므로 RA가 아니라
    충전기 단위로 저장하고, 혼잡도는 HighwayNodeCharger로 묶어 집계한다."""

    stat_id         = models.CharField(max_length=20)
    charger_id      = models.CharField(max_length=10)
    stat            = models.CharField(max_length=1, choices=STAT_CHOICES)
    stat_updated_at = models.DateTimeField(null=True, blank=True)  # API statUpdDt
    charging_since  = models.DateTimeField(null=True, blank=True)  # API nowTsdt (충전 중일 때)
    chger_type      = models.CharField(max_length=2, blank=True)   # API chgerType
    zcode           = models.CharField(max_length=2, blank=True)
    output_kw       = models.PositiveSmallIntegerField(null=True, blank=True)  # API output (kW)
    synced_at       = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = '충전기 최신 상태'
        verbose_name_plural = '충전기 최신 상태 목록'
        unique_together     = ('stat_id', 'charger_id')

    def __str__(self):
        return f'{self.stat_id}/{self.charger_id} {self.get_stat_display()}'


class PublicStation(models.Model):
    """전국 충전소 — statId 단위. 급속(50kW 이상)·완속·공동주택(H0)을 모두 담는다.
    주변 검색은 공동주택과 이용 제한 충전소를 빼고, 내 충전소의 아파트 단지는 공동주택만 쓴다."""

    stat_id       = models.CharField(max_length=20, unique=True)
    name          = models.CharField(max_length=100)
    address       = models.CharField(max_length=200, blank=True)
    latitude      = models.DecimalField(max_digits=9, decimal_places=6)
    longitude     = models.DecimalField(max_digits=9, decimal_places=6)
    operator      = models.CharField(max_length=50, blank=True)
    open_hours    = models.CharField(max_length=50, blank=True)
    connectors    = models.CharField(max_length=40, blank=True)  # "combo,chademo" 형식
    power_kw      = models.PositiveSmallIntegerField()           # 최대 출력
    charger_count = models.PositiveSmallIntegerField()           # 전체 대수
    fast_count    = models.PositiveSmallIntegerField(default=0)  # 50kW 이상 대수
    slow_count    = models.PositiveSmallIntegerField(default=0)  # 50kW 미만 대수
    kind          = models.CharField(max_length=4, blank=True)   # API kind (H0 = 공동주택)
    limited       = models.BooleanField(default=False)           # API limitYn == 'Y' (이용 제한)
    is_active     = models.BooleanField(default=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = '전국 충전소'
        verbose_name_plural = '전국 충전소 목록'
        indexes             = [models.Index(fields=['latitude', 'longitude']),
                               models.Index(fields=['kind', 'address'])]

    def __str__(self):
        return f'{self.stat_id} {self.name}'


class ChargerStatusLog(models.Model):
    """충전기 상태 변화 이력 (회전율 계산용, 2시간 보관)"""

    stat_id    = models.CharField(max_length=20)
    charger_id = models.CharField(max_length=10)
    stat       = models.CharField(max_length=1, choices=STAT_CHOICES)
    checked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = '충전기 상태 이력'
        verbose_name_plural = '충전기 상태 이력 목록'
        ordering            = ['-checked_at']
        indexes             = [models.Index(fields=['stat_id', 'checked_at'])]

    def __str__(self):
        return f'{self.stat_id}/{self.charger_id} {self.get_stat_display()}'


class StationCongestion(models.Model):
    """휴게소(RA)별 혼잡도 집계 결과 — 폴링 주기마다 갱신"""

    LEVEL_CHOICES = [
        ('smooth',      '여유'),
        ('normal',      '보통'),
        ('busy',        '혼잡'),
        ('jammed',      '만석'),
        ('unavailable', '이용 불가'),
        ('unknown',     '정보 없음'),
    ]
    WAITING_LEVELS = ('busy', 'jammed', 'unavailable')

    ra_node          = models.OneToOneField(
        HighwayNode, on_delete=models.CASCADE,
        related_name='congestion',
        limit_choices_to={'node_type': 'RA'},
    )
    level            = models.CharField(max_length=12, choices=LEVEL_CHOICES, default='unknown')
    available        = models.PositiveSmallIntegerField(default=0)
    charging         = models.PositiveSmallIntegerField(default=0)
    offline          = models.PositiveSmallIntegerField(default=0)
    total            = models.PositiveSmallIntegerField(default=0)
    change_count_30m = models.PositiveSmallIntegerField(default=0)  # 최근 30분 상태 변화 수(회전율)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = '휴게소 혼잡도'
        verbose_name_plural = '휴게소 혼잡도 목록'

    def __str__(self):
        return f'{self.ra_node.name} [{self.get_level_display()}]'


class CongestionSample(models.Model):
    """요일·시간대별 혼잡 누적 (폴링 주기마다 1표). 혼잡 패턴 안내에 쓴다."""

    ra_node         = models.ForeignKey(
        HighwayNode, on_delete=models.CASCADE,
        related_name='congestion_samples',
        limit_choices_to={'node_type': 'RA'},
    )
    weekday         = models.PositiveSmallIntegerField()  # 0=월 … 6=일 (KST)
    hour            = models.PositiveSmallIntegerField()  # 0~23 (KST)
    samples         = models.PositiveIntegerField(default=0)
    waiting_samples = models.PositiveIntegerField(default=0)  # busy/jammed/unavailable
    available_sum   = models.FloatField(default=0)            # 빈 충전기 비율 합

    class Meta:
        verbose_name        = '혼잡 패턴 표본'
        verbose_name_plural = '혼잡 패턴 표본 목록'
        unique_together     = ('ra_node', 'weekday', 'hour')


class UserSetting(models.Model):
    """사용자별 설정 (내 차 커넥터 등)"""

    CONNECTOR_CHOICES = [
        ('',        '전체'),
        ('combo',   'DC콤보'),
        ('chademo', 'DC차데모'),
        ('ac3',     'AC3상'),
        ('nacs',    'NACS(테슬라)'),
    ]

    user_key   = models.CharField(max_length=128, unique=True)
    connector  = models.CharField(max_length=10, choices=CONNECTOR_CHOICES, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = '사용자 설정'
        verbose_name_plural = '사용자 설정 목록'

    def __str__(self):
        return f'{self.user_key} [{self.connector or "전체"}]'


class PollerStatus(models.Model):
    """폴링 상태(싱글턴). 폴링 공백이 생기면 전체 재동기화 판단에 쓴다."""

    key              = models.CharField(max_length=20, primary_key=True)
    last_status_at   = models.DateTimeField(null=True, blank=True)
    last_baseline_at = models.DateTimeField(null=True, blank=True)
    last_error       = models.TextField(blank=True)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = '폴링 상태'
        verbose_name_plural = '폴링 상태'

    def __str__(self):
        return f'{self.key} (status {self.last_status_at}, baseline {self.last_baseline_at})'


class UserRoute(models.Model):
    """사용자(userKey)별 최근 방문 · 즐겨찾기 휴게소"""

    user_key     = models.CharField(max_length=128, db_index=True)
    ra_node      = models.ForeignKey(
        HighwayNode, on_delete=models.CASCADE,
        related_name='user_routes',
        limit_choices_to={'node_type': 'RA'},
    )
    is_favorite  = models.BooleanField(default=False)
    # 즐겨찾기 휴게소 상태 알림 (혼잡해지면/풀리면)
    notify_enabled   = models.BooleanField(default=False)
    last_notified_at = models.DateTimeField(null=True, blank=True)
    visit_count  = models.PositiveIntegerField(default=1)
    last_used_at = models.DateTimeField(auto_now=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = '사용자 최근/즐겨찾기 경로'
        verbose_name_plural = '사용자 최근/즐겨찾기 경로 목록'
        unique_together     = ('user_key', 'ra_node')
        ordering            = ['-last_used_at']

    def __str__(self):
        star = '★' if self.is_favorite else ''
        return f'{self.user_key} → {self.ra_node.name} {star}'


class CongestionNotifySubscription(models.Model):
    """혼잡 해소 시 알림을 받기로 한 사용자 구독"""

    user_key    = models.CharField(max_length=128, db_index=True)
    ra_node     = models.ForeignKey(
        HighwayNode, on_delete=models.CASCADE,
        related_name='notify_subscriptions',
        limit_choices_to={'node_type': 'RA'},
    )
    is_active     = models.BooleanField(default=True)
    created_at    = models.DateTimeField(auto_now_add=True)
    subscribed_at = models.DateTimeField(default=timezone.now)  # 재구독 시 갱신 — 만료 계산 기준
    notified_at   = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name        = '혼잡 해소 알림 구독'
        verbose_name_plural = '혼잡 해소 알림 구독 목록'
        unique_together     = ('user_key', 'ra_node')

    def __str__(self):
        state = '활성' if self.is_active else '완료/해지'
        return f'{self.user_key} ← {self.ra_node.name} [{state}]'

class FavoriteStation(models.Model):
    """내 충전소: 사용자가 별을 단 공용 충전소(stat_id) 또는 아파트 단지(공동주택 충전소 주소 묶음).
    이름·주소·좌표는 별 단 순간의 값을 복사해 둔다. 충전 완료 알림 신청 필드를 함께 둔다."""

    STATION = 'station'
    COMPLEX = 'complex'
    KIND_CHOICES = [(STATION, '충전소'), (COMPLEX, '아파트 단지')]

    user_key             = models.CharField(max_length=128, db_index=True)
    kind                 = models.CharField(max_length=10, choices=KIND_CHOICES)
    ref                  = models.CharField(max_length=200)  # station: stat_id, complex: 주소
    name                 = models.CharField(max_length=100)
    address              = models.CharField(max_length=200, blank=True)
    latitude             = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude            = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    consented_at         = models.DateTimeField(null=True, blank=True)  # 아파트 단지 저장 동의
    created_at           = models.DateTimeField(auto_now_add=True)
    notify_active        = models.BooleanField(default=False)
    notify_subscribed_at = models.DateTimeField(null=True, blank=True)  # 만료 계산 기준
    notify_min_kw        = models.PositiveSmallIntegerField(default=0)  # 신청 때 받은 최소 출력
    notified_at          = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name        = '내 충전소'
        verbose_name_plural = '내 충전소 목록'
        unique_together     = ('user_key', 'kind', 'ref')
        ordering            = ['created_at', 'id']

    def __str__(self):
        return f'{self.user_key} ★ {self.name}'


class FavoriteAlertFeedback(models.Model):
    """알림 뒤 '실제로 자리가 있었나요?' 응답 — 알림 규칙을 다듬는 데 쓴다."""

    user_key    = models.CharField(max_length=128, db_index=True)
    favorite    = models.ForeignKey(FavoriteStation, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='feedbacks')
    name        = models.CharField(max_length=100)
    notified_at = models.DateTimeField()
    had_spot    = models.BooleanField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name        = '내 충전소 알림 응답'
        verbose_name_plural = '내 충전소 알림 응답 목록'
        ordering            = ['-notified_at']

    def __str__(self):
        return f'{self.user_key} {self.notified_at:%m-%d %H:%M} → {self.had_spot}'
