// Service enquiries use the existing store email; no auto-submission or reservation.
(() => {
  const form = document.getElementById('music-service-form');
  const service = document.getElementById('music-service');
  const status = document.getElementById('music-service-status');
  if (!form || !service || !status) return;
  const ja = form.dataset.language === 'ja';
  const labels = ja
    ? {name:'氏名',contact:'連絡先（メール）',service:'希望サービス',date:'希望日時',people:'利用人数',details:'相談・依頼内容',budget:'予算'}
    : {name:'Name',contact:'Contact email',service:'Service',date:'Preferred date and time',people:'Number of people',details:'Enquiry details',budget:'Budget'};
  document.querySelectorAll('#music-services [data-service-choice]').forEach(link => {
    link.addEventListener('click', () => {
      const choice = link.dataset.serviceChoice;
      if (Array.from(service.options).some(option => option.value === choice)) {
        service.value = choice;
      }
    });
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const values = new FormData(form);
    const selected = service.selectedOptions[0];
    if (!selected || !selected.value) return;
    const serviceCodes = {lessons:'LESSON',events:'EVENT',venue:'VENUE',rehearsal:'REHEARSAL',private:'PRIVATE'};
    const code = serviceCodes[selected.value];
    if (!code) return;
    const title = '[DOLPHIN MUSIC] ' + code + (ja ? ' 音楽関連サービスのお問い合わせ' : ' Music service enquiry');
    const body = Object.entries(labels).map(([key,label]) => {
      const value = key === 'service' ? selected.textContent.trim() : String(values.get(key) || '').trim();
      return label + '：' + (value || (ja ? '未定・未記入' : 'Not specified'));
    }).join('\r\n\r\n');
    status.textContent = ja ? 'メールアプリで内容をご確認のうえ送信してください。まだ予約・契約は成立していません。' : 'Review and send the draft in your email app. No reservation or contract has been confirmed.';
    window.location.href = 'mailto:bardolphinsince2016@gmail.com?subject=' + encodeURIComponent(title + ' — ' + selected.textContent.trim()) + '&body=' + encodeURIComponent(body);
  });
})();
