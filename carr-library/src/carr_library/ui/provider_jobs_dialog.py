"""One visible review for a finite independent local/remote task list."""
from pathlib import Path

from ..provider_jobs import ProviderJobs, ProviderStep, MODES, MAX_STEPS, unpack_request, validate_plan
from ..provider_history import request_description
from ..provider_preferences import ProviderPreferenceStore
from ..providers import ProviderError, ProviderRequest, PROMPT_CAPABILITIES
from .api_connections import parse_budget
from .api_connection_labels import UK as API_UK
from .provider_job_labels import UK, MODE_LABELS, STATE_LABELS
from .provider_history_dialog import show_provider_history, usd
from .studio_dialog_language import accessible_caption, dialog_translator


def plan_details(plan, t):
    rows = []
    for index, step in enumerate(plan['steps'], 1):
        p = step['profile']
        request = request_description(unpack_request(step['request']))
        rows.append(t('{number}. {name}\nEndpoint: {endpoint}\nModel: {model}\nTask: {capability}\n'
            'Selected bytes: {size}; SHA-256: {digest}\nStep estimate: USD {estimate}\nOutput: {output}',
            number=index, name=p['name'], endpoint=p['endpoint'], model=p['model'],
            capability=request['capability'], size=request['size_bytes'], digest=request['data_sha256'],
            estimate=usd(step['estimate_micros']), output=step['output']))
        rows[-1] += '\n' + t('Input and speaker permission: explicitly confirmed.' if request['rights_confirmed'] is True
                              else 'No separate input-rights confirmation is recorded for this task.')
    rows.append(t('Output licence: unverified. Provider terms and any additional rights still apply.'))
    return t('Mode: {mode}\nSteps: {count}\nTotal approved estimate: USD {estimate}\n'
        'All inputs are fixed before approval. No generated output is sent to another provider.\n\n'
        '{steps}\n\nExternal providers may retain submitted data according to their terms. '
        'Interrupted or uncertain requests are not repeated.', mode=t(MODE_LABELS[plan['mode']]),
        count=len(plan['steps']), estimate=usd(plan['budget_micros']), steps='\n\n'.join(rows))


def reviewed_plan_policies(service, preferences, project, plan):
    """Bind the explicit whole-plan review to the existing current task policies."""
    if preferences.root != service.root:
        raise ProviderError('The selected library changed. Reopen this dialog.')
    token = preferences.load(project).token
    policies = []
    for step in plan['steps']:
        request = unpack_request(step['request'])
        profile = service._current(step['profile'], request.capability)
        _, policy = preferences.task(request.capability, project=project,
                                     override=profile, mode=plan['mode'])
        if policy.preference_token != token:
            raise ProviderError('Provider preferences changed after review. Review the task again.')
        policies.append((policy, profile))
    check_plan_policies(preferences, policies)
    return tuple(policies)


def check_plan_policies(preferences, policies):
    for policy, profile in policies:
        policy.check(preferences, profile)


def show_provider_jobs(frame, *, prepare_request=None, preference_store=None, project=None):
    """The optional shared picker receives this live dialog as modal parent."""
    import wx
    t = dialog_translator(frame, {**API_UK, **UK})
    library = frame.library
    service = ProviderJobs(library.root)
    preferences = preference_store or ProviderPreferenceStore(library.root, service.store)
    active = getattr(frame, 'active', None)
    project = project or (active[0] if isinstance(active, tuple) and active else 'library')
    handoff = None

    class Dialog(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title=t('Provider plans'), size=(900, 760))
            self.SetName(t('Provider plans'))
            self.translate = t
            self.steps, self.saved = [], []
            layout = wx.BoxSizer(wx.VERTICAL)
            layout.Add(wx.StaticText(self, label=t('Plan mode')), 0, wx.ALL, 8)
            self.mode = wx.Choice(self, choices=[t(MODE_LABELS[m]) for m in MODES])
            self.mode.SetName(t('Plan mode'))
            try:
                initial_mode = preferences.load(project).preferences.mode
            except ProviderError:
                # Historical choices remain readable, but cannot select a
                # remote mode before their separate restored-choice review.
                initial_mode = 'LOCAL_ONLY'
            self.mode.SetSelection(MODES.index(initial_mode))
            layout.Add(self.mode, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self, label=t('Steps to review')), 0, wx.LEFT, 8)
            self.steps_list = wx.ListBox(self)
            self.steps_list.SetName(t('Steps to review'))
            layout.Add(self.steps_list, 1, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self, label=t('Plan details')), 0, wx.LEFT, 8)
            self.details = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.details.SetName(t('Plan details'))
            layout.Add(self.details, 2, wx.EXPAND | wx.ALL, 8)
            buttons = wx.WrapSizer(wx.HORIZONTAL)
            for label, action in [('&Add step', self.add), ('&Remove step', self.remove),
                                  ('Re&view and run', self.run_new)]:
                self.button(buttons, label, action)
            layout.Add(buttons, 0, wx.EXPAND)
            layout.Add(wx.StaticText(self, label=t('Saved plans')), 0, wx.LEFT, 8)
            self.saved_list = wx.ListBox(self)
            self.saved_list.SetName(t('Saved plans'))
            self.saved_list.Bind(wx.EVT_LISTBOX, self.describe_saved)
            layout.Add(self.saved_list, 1, wx.EXPAND | wx.ALL, 8)
            other = wx.WrapSizer(wx.HORIZONTAL)
            self.button(other, 'Review and &continue', self.resume)
            self.button(other, '&History and costs', self.history)
            close = wx.Button(self, wx.ID_CLOSE, t('Cl&ose'))
            close.SetName(accessible_caption(t('Cl&ose')))
            close.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(wx.ID_CLOSE))
            other.Add(close, 0, wx.ALL, 4)
            layout.Add(other, 0, wx.EXPAND)
            self.SetEscapeId(wx.ID_CLOSE)
            self.SetSizer(layout)
            self.refresh()

        def button(self, sizer, label, action):
            button = wx.Button(self, label=t(label))
            button.SetName(accessible_caption(t(label)))
            button.Bind(wx.EVT_BUTTON, action)
            sizer.Add(button, 0, wx.ALL, 4)

        def current(self):
            if (frame.library is not library or getattr(frame, '_closing', False)
                    or Path(frame.library.root).absolute() != service.root):
                raise ValueError(t('The selected library changed. Reopen this dialog.'))

        def error(self, exc):
            self.details.SetValue(t(str(exc)))
            self.details.SetFocus()

        def prompt(self, title, label, value='', *, password=False, multiline=False):
            style = wx.OK | wx.CANCEL | (wx.TE_PASSWORD if password else 0) | (wx.TE_MULTILINE if multiline else 0)
            chooser = wx.TextEntryDialog(self, t(label), t(title), value, style=style)
            try:
                return chooser.GetValue() if chooser.ShowModal() == wx.ID_OK else None
            finally:
                chooser.Destroy()

        def input_files(self, title, wildcard, *, multiple=False):
            style = wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | (wx.FD_MULTIPLE if multiple else 0)
            chooser = wx.FileDialog(self, t(title), wildcard=t(wildcard), style=style)
            try:
                if chooser.ShowModal() != wx.ID_OK:
                    return None
                return tuple(Path(p) for p in (chooser.GetPaths() if multiple else [chooser.GetPath()]))
            finally:
                chooser.Destroy()

        def choose(self, title, items):
            chooser = wx.SingleChoiceDialog(self, t(title), t(title), items)
            try:
                return chooser.GetSelection() if chooser.ShowModal() == wx.ID_OK else None
            finally:
                chooser.Destroy()

        def refresh(self):
            self.steps_list.SetItems([t('{number}. {name}; {capability}; {scope}; USD {estimate}; {output}',
                number=i, name=s.profile.name, capability=s.request.capability,
                scope=t('local' if s.profile.local else 'external'), estimate=usd(s.estimate_micros), output=s.output)
                for i, s in enumerate(self.steps, 1)])
            if self.steps:
                self.steps_list.SetSelection(len(self.steps) - 1)
            else:
                self.details.ChangeValue(t('No steps selected. Opening this dialog sends nothing.'))
            try:
                self.saved = list(reversed(service.summaries()))
                self.saved_list.SetItems([t('{created}: {mode}; {completed}/{total}; {status}',
                    created=s['created'], mode=t(MODE_LABELS[s['mode']]),
                    completed=s['completed'] if s['completed'] is not None else t('unknown'),
                    total=s['total'], status=t(STATE_LABELS[s['status']] if s.get('state_available', True)
                                              else 'Inactive: progress record is missing')) for s in self.saved])
                if self.saved:
                    self.saved_list.SetSelection(0)
            except Exception as exc:
                self.error(exc)

        def prompt_task(self, profile, capability):
            text = self.prompt('Task data', 'Only this exact text will be sent to the selected service.', multiline=True)
            if text is None:
                return None
            voice = self.prompt('Voice', 'Provider voice ID') if capability == 'tts' else None
            if capability == 'tts' and voice is None:
                return None
            duration = None
            if capability in ('music', 'sound_effects'):
                duration = self.prompt('Duration', 'Duration in seconds for this request', '10')
                if duration is None:
                    return None
                duration = int(duration)
            return ProviderRequest(capability, text, voice, duration), '', 'result.txt' if capability == 'llm' else 'result.mp3'

        def add(self, event):
            try:
                self.current()
                if len(self.steps) >= MAX_STEPS:
                    raise ValueError(t('Add at most 16 steps to one reviewed plan.'))
                allowed = PROMPT_CAPABILITIES | ({'transcription', 'voice_cloning', 'ocr'} if prepare_request else set())
                profiles = [p for p in service.store.profiles() if set(p.capabilities) & allowed]
                if not profiles:
                    raise ValueError(t('No compatible saved profiles. Add a connection first.'))
                selected = self.choose('Choose a saved connection', [t('{name}; {model}; {scope}',
                    name=p.name, model=p.model, scope=t('local' if p.local else 'external')) for p in profiles])
                if selected is None:
                    return
                profile = profiles[selected]
                capabilities = [c for c in profile.capabilities if c in allowed]
                index = self.choose('Choose a task', capabilities)
                if index is None:
                    return
                capability = capabilities[index]
                prepared = (prepare_request(self, profile, capability, testing=False,
                            task_mode=MODES[self.mode.GetSelection()], for_plan=True) if prepare_request
                            else self.prompt_task(profile, capability))
                if prepared is None:
                    return
                if capability in ('transcription', 'voice_cloning', 'ocr'):
                    from .provider_audio_tasks import ReviewedAudioTask
                    from .provider_ocr_tasks import ReviewedImageTask
                    expected = ReviewedImageTask if capability == 'ocr' else ReviewedAudioTask
                    if type(prepared) is not expected:
                        raise ValueError('Use the reviewed immutable task returned by the existing picker.')
                    self.current()
                    self.steps.append(ProviderStep(profile, prepared.request, Path(prepared.output), prepared.estimate_micros))
                    self.refresh()
                    return
                request, details, filename = prepared
                value = '0' if profile.local else self.prompt('Approved estimated cost',
                    'Maximum estimate in USD for this step. Actual billing may differ.')
                if value is None:
                    return
                estimate = parse_budget(value)
                chooser = wx.FileDialog(self, t('Choose a new result file'), defaultFile=filename, style=wx.FD_SAVE)
                try:
                    if chooser.ShowModal() != wx.ID_OK:
                        return
                    output = Path(chooser.GetPath())
                finally:
                    chooser.Destroy()
                self.current()
                self.steps.append(ProviderStep(profile, request, output, estimate))
                self.refresh()
                if details:
                    self.details.SetValue(details)
            except Exception as exc:
                self.error(exc)

        def remove(self, event):
            index = self.steps_list.GetSelection()
            if not 0 <= index < len(self.steps):
                self.error(ValueError(t('Choose a step to remove.')))
                return
            del self.steps[index]
            self.refresh()

        def dispatch(self, job, digest, policies):
            nonlocal handoff
            self.current()
            def reviewed_cancelled():
                if (frame.library is not library or getattr(frame, '_closing', False)
                        or Path(frame.library.root).absolute() != service.root):
                    raise ProviderError('The selected library changed. Reopen this dialog.')
                check_plan_policies(preferences, policies)
                return frame.cancel_event.is_set()
            def start():
                if not frame or getattr(frame, '_closing', False) or frame.library is not library:
                    return
                def work():
                    try:
                        return service.run(job, approved=True, expected_plan_sha256=digest,
                                           cancelled=reviewed_cancelled)
                    except ProviderError as exc:
                        raise ProviderError(t(str(exc))) from None
                frame.run_job(t('Running reviewed provider plan'),
                    work,
                    done=lambda result: frame.report(t('Provider plan: {completed}/{total} completed; {status}. '
                        'Results and costs remain in provider history.', completed=result['completed'],
                        total=result['total'], status=t(STATE_LABELS[result['status']]))))
            handoff = start
            self.EndModal(wx.ID_OK)

        def run_new(self, event):
            try:
                self.current()
                review = service.review(tuple(self.steps), mode=MODES[self.mode.GetSelection()])
                plan = validate_plan(review.data)
                policies = reviewed_plan_policies(service, preferences, project, plan)
                details = plan_details(plan, t)
                self.details.SetValue(details)
                if wx.MessageBox(t('{details}\n\nRun these exact steps now?', details=details),
                    t('Approve the complete provider plan'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                self.current()
                check_plan_policies(preferences, policies)
                job = service.submit(review, approved=True)
                self.dispatch(job, review.fingerprint, policies)
            except Exception as exc:
                self.error(exc)

        def selected_plan(self):
            self.current()
            index = self.saved_list.GetSelection()
            if not 0 <= index < len(self.saved):
                raise ValueError(t('Choose a saved plan.'))
            return self.saved[index]

        def describe_saved(self, event=None):
            try:
                saved = self.selected_plan()
                plan, state = service.load(saved['id'], allow_missing_state=True)
                text = plan_details(plan, t)
                if state is None:
                    from ..provider_jobs import MISSING_PROGRESS
                    text = t(MISSING_PROGRESS) + '\n\n' + text
                self.details.ChangeValue(text)
            except Exception as exc:
                self.error(exc)

        def resume(self, event):
            try:
                saved = self.selected_plan()
                plan, state = service.load(saved['id'])
                policies = reviewed_plan_policies(service, preferences, project, plan)
                details = plan_details(plan, t)
                message = t('{details}\n\nCompleted: {completed}/{total}. Continue only the remaining reviewed steps now?',
                            details=details, completed=len(state['completed']), total=len(plan['steps']))
                if wx.MessageBox(message, t('Approve the complete provider plan'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                check_plan_policies(preferences, policies)
                self.dispatch(saved['id'], saved['plan_sha256'], policies)
            except Exception as exc:
                self.error(exc)

        def history(self, event):
            nonlocal handoff
            self.current()
            handoff = lambda: show_provider_history(frame) if frame and frame.library is library and not getattr(frame, '_closing', False) else None
            self.EndModal(wx.ID_OK)

    dialog = Dialog()
    dialog_id = dialog.GetId()
    def after_plan_destroyed(event):
        nonlocal handoff
        if event.GetId() == dialog_id and handoff is not None:
            callback, handoff = handoff, None
            wx.CallAfter(callback)
        event.Skip()
    try:
        dialog.ShowModal()
        if handoff is not None:
            dialog.Bind(wx.EVT_WINDOW_DESTROY, after_plan_destroyed, id=dialog_id)
    finally:
        dialog.Destroy()

