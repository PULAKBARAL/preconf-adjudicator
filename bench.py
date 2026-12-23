"""Path B gas benchmark. Python 3.11 to 3.14.
Only connects to a fresh loopback Anvil with disposable test accounts."""
import os, sys, tempfile, pathlib, json, subprocess, time, socket, urllib.request, hashlib
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
tools=Path(os.environ.get('PATHB_TOOLS',Path(tempfile.gettempdir())/'pathb-tools-171'))
EXE='.exe' if os.name=='nt' else ''   # setup.py fetches the Windows binaries
sys.path.insert(0,str(tools/'lib'))
import ckzg
from eth_account import Account
from eth_abi import encode,decode
from eth_utils import keccak
from collections import Counter

def run(name,*args):
    return subprocess.check_output([str(tools/(name+EXE)),*args],text=True)
def rpc(method,*args):
    data=json.dumps(dict(jsonrpc='2.0',method=method,id=1,params=args)).encode()
    with urllib.request.urlopen(urllib.request.Request(url,data,{'Content-Type':'application/json'}),timeout=30) as f:
        response=json.load(f)
    if 'error' in response: raise RuntimeError(response['error'])
    return response['result']
def call(sig,args):
    types=[t for t in sig.split('(')[1][:-1].split(',') if t]   # empty for no-argument functions
    return keccak(text=sig)[:4]+encode(types,args)
def send(account,data,target=None,blob=None,value=0):
    tx=dict(chainId=31337,nonce=int(rpc('eth_getTransactionCount',account.address,'latest'),16),
            gas=5000000,maxFeePerGas=10000000000,maxPriorityFeePerGas=1000000000,
            data=data,value=value,type=2)
    if target: tx['to']=bytes.fromhex(target[2:])
    if blob: tx.update(type=3,maxFeePerBlobGas=1000000000)
    signed=account.sign_transaction(tx,blobs=[blob] if blob else None)
    txid=rpc('eth_sendRawTransaction','0x'+signed.raw_transaction.hex())
    for _ in range(100):
        receipt=rpc('eth_getTransactionReceipt',txid)
        if receipt: break
        time.sleep(.05)
    assert receipt and receipt['status']=='0x1',receipt
    return receipt
def balance(addr): return int(rpc('eth_getBalance',addr,'latest'),16)
def owed(addr,who): return int(rpc('eth_call',{'to':addr,'data':'0x'+call('owed(address)',[who]).hex()},'latest'),16)
def artifact(f,name): return bytes.fromhex(json.loads(Path(f'out/{f}/{name}.json').read_text())['bytecode']['object'][2:])
def word(x): return x.to_bytes(32,'big')
R=0x73eda753299d7d483339d80809a1d80553bda402fffe5bfeffffffff00000001
setup=ckzg.load_trusted_setup(str(next((tools/'lib').rglob('kzg_trusted_setup.txt'))),0)
# PUBLIC TEST KEYS, NOT SECRETS. The four private keys are simply the numbers 1, 2, 3 and 4.
# Everyone knows them and bots watch their addresses. Use them only on this throwaway local
# Anvil chain. Never send real funds to them.
seq,challenger,victim,insurance=[Account.from_key(word(i)) for i in range(1,5)]
signature='slash(address,bytes32,uint16,uint8,bytes32,bytes32,uint256,bytes,bytes,bytes32[20])'
def case(label,slot,insurer=None):
    ins=insurer or insurance.address
    sid=keccak(text='Path B sample swap')
    digest=int.from_bytes(keccak(encode(['address','bytes32'],[victim.address,sid])),'big')%(R-1)+1
    # Construct a sparse tree from 256 distinct populated buckets away from the queried key.
    idx=digest%(1<<20)
    leaves={(idx^i):keccak(word(i)) for i in range(1,257)}
    empty=word(0)
    siblings=[]
    for depth in range(20):
        siblings.append(leaves.get(idx^1,empty))
        leaves={k:keccak(leaves.get(2*k,empty)+leaves.get(2*k+1,empty)) for k in {i//2 for i in leaves}}
        empty=keccak(empty+empty)
        idx//=2
    root=leaves[0]
    blob=b''.join(word(int.from_bytes(keccak(word(i)),'big')%(R-1)+1) for i in range(128))+bytes(32*(4096-128))
    commitment=ckzg.blob_to_kzg_commitment(blob,setup)
    versioned=b'\x01'+hashlib.sha256(commitment).digest()[1:]
    z=word(pow(7,((R-1)//4096)*int(f'{slot:012b}'[::-1],2),R))
    proof,y=ckzg.compute_kzg_proof(blob,z,setup)
    assert ckzg.verify_kzg_proof(commitment,z,y,proof,setup)
    assert y==blob[slot*32:slot*32+32]
    deploy=send(seq,code+encode(['uint64','address'],[17,ins]),value=10**18)
    addr=deploy['contractAddress']
    post=send(seq,call('post(bytes32)',[root]),addr,blob)
    assert rpc('eth_call',{'to':addr,'data':'0x'+keccak(text='posted()')[:4].hex()},'latest')=='0x'+versioned.hex()
    msg=keccak(encode(['uint256','address','uint256','uint64','uint16'],[31337,addr,digest,17,slot]))
    sig=seq.unsafe_sign_hash(msg)
    args=[victim.address,sid,slot,sig.v,word(sig.r),word(sig.s),int.from_bytes(y,'big'),commitment,proof,siblings]
    def reject(index,replacement,reason):
        a=args.copy()
        a[index]=replacement
        try: rpc('eth_call',{'from':challenger.address,'to':addr,'data':'0x'+call(signature,a).hex()},'latest')
        except RuntimeError as e:
            assert reason in str(e),e
            return
        raise AssertionError(reason)
    reject(2,slot+1,'signature')
    reject(6,digest,'slot')
    reject(7,bytes(48),'opening')
    reject(8,bytes(48),'opening')
    reject(9,[word(1)]+siblings[1:],'state')
    data=call(signature,args)
    recipients=[victim.address,challenger.address,ins]
    before=list(map(balance,recipients))
    receipt=send(challenger,data,addr)
    reject(2,slot,'inactive')
    gas=int(receipt['gasUsed'],16)
    delta=[balance(a)-b for a,b in zip(recipients,before)]
    delta[1]+=gas*int(receipt['effectiveGasPrice'],16)
    if insurer is None:
        assert delta==[8*10**17,10**17,10**17] and balance(addr)==0 and len(receipt['logs'])==1
        assert all(owed(addr,a)==0 for a in recipients)
    else:
        # Victim and challenger are paid; the hostile insurer's share is credited, not lost.
        assert delta==[8*10**17,10**17,0] and balance(addr)==10**17 and len(receipt['logs'])==2
        assert owed(addr,ins)==10**17 and owed(addr,victim.address)==0 and owed(addr,challenger.address)==0
        try: rpc('eth_call',{'from':challenger.address,'to':addr,'data':'0x'+call('withdraw()',[]).hex()},'latest'); raise AssertionError('nothing')
        except RuntimeError as e: assert 'nothing' in str(e),e
    trace=rpc('debug_traceTransaction',receipt['transactionHash'],{'disableStorage':True,'disableMemory':True,'disableStack':True})
    ops=Counter()
    # The raw CALL charge includes forwarded gas. Adjacent parent-frame
    # balances account for unused gas returned from precompiles and EOAs.
    steps=[s for s in trace['structLogs'] if s['depth']==trace['structLogs'][0]['depth']]
    assert steps[-1]['op']=='STOP'
    calls=[]
    for step,nxt in zip(steps,steps[1:]):
        cost=step['gas']-nxt['gas']
        ops[step['op']]+=cost
        if step['op'] in ('CALL','STATICCALL'): calls.append(cost)
    intrinsic=21000+16*len(data)-12*data.count(0)
    assert sum(ops.values())==gas-intrinsic and len(calls)==5
    summary=dict(slot=slot,insurer=ins,contract=addr,gas=gas,intrinsic=intrinsic,execution=gas-intrinsic,netCalls=calls,calldataBytes=len(data),zeroBytes=data.count(0),
                 breakEvenGwei=1e8/gas,opcodeSum=sum(ops.values()),opcodes=dict(ops))
    print(label,gas,intrinsic,gas-intrinsic,sum(ops.values()),calls,flush=True)
    Path('results/'+label+'.json').write_text(json.dumps(dict(summary=summary,receipt=receipt,post=post,calldata='0x'+data.hex(),root=root.hex(),versionedHash=versioned.hex()),indent=2))
    return summary

Path('results').mkdir(exist_ok=True)
print(run('forge','build','--offline','--use',str(tools/('solc'+EXE))))
code=bytes.fromhex(json.loads(Path('out/PathB.sol/PathB.json').read_text())['bytecode']['object'][2:])
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0))
    port=sock.getsockname()[1]
url=f'http://127.0.0.1:{port}'
proc=subprocess.Popen([str(tools/('anvil'+EXE)),'--hardfork','cancun','--port',str(port),'--host','127.0.0.1','--silent','--steps-tracing'],stdout=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            assert rpc('eth_chainId')=='0x7a69'
            break
        except OSError: time.sleep(.1)
    for a in [seq,challenger,victim,insurance]: rpc('anvil_setBalance',a.address,hex(10**20))
    result={'versions':[run(n,'--version') for n in ['forge','anvil','solc']],'bytecodeSHA256':hashlib.sha256(code).hexdigest()}
    for name,slot in [('empty',193),('different',73)]: result[name]=case(name,slot)
    # Hostile-recipient cases (empty-slot variant). The sequencer chooses the insurer address.
    for name in ['Reverter','GasBurner','Wallet']:
        helper=send(seq,artifact('Helpers.sol',name))['contractAddress']
        result['insurer'+name]=case('insurer'+name,193,helper)
    # The smart-contract wallet could not take the 2,300-gas push but can pull its share.
    w,p=result['insurerWallet']['insurer'],result['insurerWallet']['contract']
    pull=send(challenger,call('pull(address)',[p]),w)
    assert balance(w)==10**17 and balance(p)==0 and owed(p,w)==0
    result['walletPullGas']=int(pull['gasUsed'],16)
    print('wallet pull',result['walletPullGas'],flush=True)
    Path('results/summary.json').write_text(json.dumps(result,indent=2))
finally:
    proc.terminate()
    proc.wait()

