#!/usr/bin/env bash
# 역할: AWS 설치 조건과 비용 입력 조회
# 실행: AWS 인증된 WSL/Linux, 도구 prepare 전
# 입출력·영향: AWS API → .local/aws/preflight; 인프라 생성 없음, IPv4 단가는 코드 가정
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
mkdir -p .local/aws/preflight
aws sts get-caller-identity > .local/aws/preflight/identity.json
aws service-quotas get-service-quota --service-code ec2 --quota-code L-1216C47A --query 'Quota.{Name:QuotaName,Value:Value}' > .local/aws/preflight/vcpu-quota.json
cat .local/aws/preflight/vcpu-quota.json
aws ec2 describe-images --owners 099720109477 --filters 'Name=name,Values=ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-arm64-server-*' 'Name=architecture,Values=arm64' 'Name=state,Values=available' --query 'sort_by(Images,&CreationDate)[-1].{ImageId:ImageId,Name:Name,Architecture:Architecture,CreationDate:CreationDate}' > .local/aws/preflight/ami.json
cat .local/aws/preflight/ami.json
aws ec2 describe-instance-type-offerings --location-type availability-zone --filters Name=location,Values=ap-northeast-2a Name=instance-type,Values=t4g.small,t4g.medium,t4g.large --query 'InstanceTypeOfferings[].InstanceType'
for size in small medium large; do
  aws pricing get-products --region us-east-1 --service-code AmazonEC2 --filters "Type=TERM_MATCH,Field=instanceType,Value=t4g.$size" 'Type=TERM_MATCH,Field=regionCode,Value=ap-northeast-2' 'Type=TERM_MATCH,Field=operatingSystem,Value=Linux' 'Type=TERM_MATCH,Field=tenancy,Value=Shared' 'Type=TERM_MATCH,Field=preInstalledSw,Value=NA' 'Type=TERM_MATCH,Field=capacitystatus,Value=Used' --output json > ".local/aws/preflight/price-$size.json"
done
aws pricing get-products --region us-east-1 --service-code AmazonEC2 --filters 'Type=TERM_MATCH,Field=regionCode,Value=ap-northeast-2' 'Type=TERM_MATCH,Field=locationType,Value=AWS Region' 'Type=TERM_MATCH,Field=volumeApiName,Value=gp3' 'Type=TERM_MATCH,Field=productFamily,Value=Storage' --output json > .local/aws/preflight/price-gp3.json
python3 - <<'PY'
import json,pathlib
root=pathlib.Path('.local/aws/preflight')
prices={}
for name in ['small','medium','large','gp3']:
    entries=json.loads((root/f'price-{name}.json').read_text())['PriceList']
    rates=[]
    for entry in entries:
        product=json.loads(entry)
        if name=='gp3' and product['product']['attributes'].get('ebsAzConfiguration','single-az')!='single-az':
            continue
        for term in product['terms'].get('OnDemand',{}).values():
            for dim in term['priceDimensions'].values():
                rates.append({'price':float(dim['pricePerUnit']['USD']),'unit':dim['unit']})
    if len(rates)!=1: raise RuntimeError(f'Unexpected pricing dimensions for {name}: {rates}')
    prices[name]=rates[0]
usd=336*(prices['small']['price']+prices['medium']['price']+2*prices['large']['price'])+100*prices['gp3']['price']*14/30+4*336*0.005
result={'USD_unit_prices':prices,'14_day_estimate_USD_before_tax_and_traffic':round(usd,2),'hours':336,'gp3_GiB':100,'IPv4':4}
(root/'estimate.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
PY
