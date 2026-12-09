(() => {
  'use strict';
  const form = document.getElementById('vendorSignupForm');
  const industry = form.elements.industry;
  const other = form.elements.industryOther;
  const otherField = document.getElementById('vendorIndustryOther');
  const message = document.getElementById('vendorFormMessage');
  const opportunities = document.getElementById('vendorOpportunities');
  const button = form.querySelector('button[type=submit]');
  let lastBody = '', submissionId = '';
  const updateIndustry = () => {
    const active = industry.value === 'Other';
    otherField.hidden = !active;
    other.required = active;
    other.disabled = !active;
  };
  function show(text, isError = false) {
    message.textContent = text;
    message.dataset.error = String(isError);
  }
  industry.addEventListener('change', updateIndustry);
  updateIndustry();
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (button.disabled) return;
    const data = new FormData(form);
    const fields = ['businessName', 'contactName', 'email', 'industry', 'industryOther',
      'city', 'state', 'website', 'businessDescription', 'setupNotes'];
    const answers = Object.fromEntries(fields.map(name => [name, String(data.get(name) || '').trim()]));
    answers.eventsInterestedIn = data.getAll('eventsInterestedIn');
    if (!answers.eventsInterestedIn.length) {
      show('Choose at least one opportunity, or select “Not sure yet”.', true);
      opportunities.querySelector('input').focus();
      return;
    }
    button.disabled = true;
    button.textContent = 'Sending…';
    show('');
    try {
      const body = JSON.stringify(answers);
      if (body !== lastBody) {
        submissionId = crypto.randomUUID();
        lastBody = body;
      }
      const response = await fetch('https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({type: 'vendor_questionnaire_v1', submissionId, consent: data.has('consent'), answers}),
      });
      const result = await response.json();
      if (!response.ok || result.accepted !== 'vendor_questionnaire_v1') {
        // Older signup handlers cannot accept the nested payload. Never show a false success.
        show(response.status === 400 && result.questionnaire === 'vendor_questionnaire_v1' && typeof result.message === 'string'
          ? result.message : 'We couldn’t confirm that your questionnaire was saved. Your answers are still here. Please try again.', true);
        message.focus();
        return;
      }
      show('Thanks. Your vendor questionnaire was received.');
      form.reset();
      updateIndustry();
      lastBody = '';
      message.focus();
    } catch {
      show('We couldn’t confirm that your questionnaire was saved. Your answers are still here. Please try again.', true);
      message.focus();
    } finally {
      button.disabled = false;
      button.textContent = 'Send my questionnaire';
    }
  });
})();
