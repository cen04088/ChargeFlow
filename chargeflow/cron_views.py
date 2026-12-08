"""예약 작업을 HTTP로 실행하는 엔드포인트.

Supabase pg_cron + pg_net이 10분마다 호출한다.
(전국 충전소 동기화는 30분 걸려서 GitHub Actions에서 돌린다.)
Authorization: Bearer <CRON_SECRET> 헤더가 맞아야만 실행된다.
"""
import hmac
import io
import os

from django.core.management import call_command
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

JOBS = {
    'poll': lambda: call_command('poll_charger_status', stdout=io.StringIO(), stderr=io.StringIO()),
}


def _authorized(request):
    secret = os.getenv('CRON_SECRET', '')
    if not secret:
        return False
    given = request.headers.get('Authorization', '')
    return hmac.compare_digest(given, f'Bearer {secret}')


@csrf_exempt
@require_http_methods(['GET', 'POST'])
def run_job(request, job):
    if not _authorized(request):
        return JsonResponse({'detail': 'forbidden'}, status=403)
    fn = JOBS.get(job)
    if fn is None:
        return JsonResponse({'detail': 'unknown job'}, status=404)
    fn()
    return JsonResponse({'ok': True, 'job': job})
