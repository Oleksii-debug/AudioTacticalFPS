"""Data authorization remains independent of signed managed operations.

This is the actual entitlement/controller contract, not execution of library,
voice, project, queue or desktop operations. Keys and protected vault are synthetic.
"""
import pytest
from carr_library.delivery_contract import (DecisionReason, DecisionState,
    EntitlementRequest, IntegrationContext, USER_DATA_ACTIONS)
from carr_library.security._files import TrustError
from carr_library.security.controller import TrustController
from carr_library.security.entitlements import EntitlementStore, private_status
from .conftest import MemoryAnchor, accept, envelope, grant


@pytest.mark.parametrize('state,mode,render', [
    ('no-grant', 'needs-import', DecisionState.UNAVAILABLE),
    ('valid', 'valid', DecisionState.ALLOWED),
    ('grace', 'offline-grace', DecisionState.ALLOWED),
    ('expired', 'expired', DecisionState.DENIED),
    ('revoked', 'revoked', DecisionState.DENIED),
    ('corrupt', 'attention', DecisionState.UNAVAILABLE),
    ('missing', 'attention', DecisionState.UNAVAILABLE),
    ('clock-rollback', 'attention', DecisionState.UNAVAILABLE),
    ('vault-unavailable', 'attention', DecisionState.UNAVAILABLE),
])
def test_data_access_contract_survives_managed_state(tmp_path, signer, policy, clock, monkeypatch,
                                                     state, mode, render):
    anchor = MemoryAnchor()
    store = EntitlementStore(tmp_path, policy, anchor, clock=clock)
    if state != 'no-grant':
        accept(store, envelope(signer, grant(clock, revoked=state == 'revoked')))
    if state == 'grace':
        clock.now += 31 * 86400
    elif state == 'expired':
        clock.now += 61 * 86400
    elif state == 'corrupt':
        store.current_path.write_bytes(b'corrupt synthetic grant')
    elif state == 'missing':
        store.current_path.unlink()
    elif state == 'clock-rollback':
        clock.now -= 301
    elif state == 'vault-unavailable':
        def unavailable():
            raise TrustError('synthetic private vault failure')
        monkeypatch.setattr(anchor, 'load', unavailable)
    context = IntegrationContext(policy.product, '1', 'stable')
    controller = TrustController(entitlement=store, context=context)
    status = store.status()
    assert status.mode == mode
    boundary = controller.entitlement_boundary
    assert boundary.decide(EntitlementRequest(context, 'render-test', 'render')).state == render
    # Prove data actions do not even consult the managed authority.
    calls = []
    def never(*args, **kwargs):
        calls.append(True)
        raise AssertionError('Managed provider must not handle reserved data actions')
    monkeypatch.setattr(controller.entitlement_provider, 'describe', never)
    monkeypatch.setattr(controller.entitlement_provider, 'decide', never)
    assert len(USER_DATA_ACTIONS) == 10
    for action in sorted(USER_DATA_ACTIONS):
        decision = boundary.decide(EntitlementRequest(context, 'data-test', action))
        assert decision.state is DecisionState.ALLOWED
        assert decision.reason is DecisionReason.DATA_ACCESS_PRESERVED
        assert status.permits(action)
    assert calls == []
    assert 'synthetic private vault failure' not in controller.status_text()


def test_private_installation_does_not_need_managed_authority_for_data():
    controller = TrustController()
    context = IntegrationContext('carr-test', '1', 'stable')
    for action in USER_DATA_ACTIONS:
        result = controller.entitlement_boundary.decide(EntitlementRequest(context, 'private-test', action))
        assert result.state is DecisionState.ALLOWED
        assert result.reason is DecisionReason.DATA_ACCESS_PRESERVED
        assert private_status().permits(action)
    assert 'Private perpetual' in controller.status_text()
