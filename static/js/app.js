document.addEventListener('DOMContentLoaded', () => {
    const reportLink = document.querySelector('[data-report-link]');
    if (reportLink) {
        const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        if (zone) {
            const destination = new URL(reportLink.href);
            destination.searchParams.set('tz', zone);
            reportLink.href = destination.href;
        }
    }
    const loading = document.querySelector('[data-navigation-loading]');
    const navigation = document.querySelector('[data-loading-navigation]');
    let loadingDelay;
    function showLoadingIfSlow() {
        if (!loading) return;
        clearTimeout(loadingDelay);
        loadingDelay = setTimeout(() => { loading.hidden = false; }, 250);
    }
    function resetLoading() {
        clearTimeout(loadingDelay);
        if (loading) loading.hidden = true;
    }
    if (navigation) {
        navigation.addEventListener('click', event => {
            const link = event.target.closest('a[href]');
            if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
                event.shiftKey || event.altKey || link.href === window.location.href) return;
            showLoadingIfSlow();
        });
        window.addEventListener('pagehide', resetLoading);
        window.addEventListener('keydown', event => {
            if (event.key === 'Escape') resetLoading();
        });
    }

    const dashboardLink = document.querySelector('[data-dashboard-link]');
    if (dashboardLink) {
        const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        const zoneParam = zone ? 'tz' : 'offset';
        const zoneValue = zone || new Date().getTimezoneOffset();
        const destination = new URL(dashboardLink.href);
        destination.searchParams.set(zoneParam, zoneValue);
        dashboardLink.href = destination.href;

        const localPage = ['/', '/reminders', '/history', '/report'].includes(location.pathname);
        if (localPage && document.querySelector('main').dataset.zone !== zone &&
            !new URL(location.href).searchParams.has('offset') &&
            !new URL(location.href).searchParams.has('tz')) {
            const current = new URL(window.location.href);
            current.searchParams.set(zoneParam, zoneValue);
            showLoadingIfSlow();
            window.location.replace(current.href);
            return;
        }
    }

    const privateContent = document.querySelector('[data-private-history]');
    if (privateContent) {
        window.addEventListener('pagehide', event => {
            if (event.persisted) privateContent.style.visibility = 'hidden';
        });
        window.addEventListener('pageshow', event => {
            if (event.persisted) {
                showLoadingIfSlow();
                window.location.reload();
            }
        });
    }

});

const cadence = document.getElementById('cadence');
if (cadence) {
    const interval = document.getElementById('interval');
    function showInterval() {
        interval.hidden = cadence.value !== 'custom';
        interval.querySelector('input').disabled = interval.hidden;
    }
    cadence.addEventListener('change', showInterval);
    showInterval();
}
