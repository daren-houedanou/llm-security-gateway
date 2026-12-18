.PHONY: data baseline encoder bench test run
data:      ; python -m dataset_fr.build --out data
baseline:  ; python -m training.train_baseline --data data --out models/baseline
encoder:   ; python -m training.train_encoder --base almanach/camembertv2-base --data data --out models/encoder
bench:     ; python -m bench.run_bench --systems regex,baseline,gardefou,encoder,gardefou-encoder --update-readme
test:      ; python -m pytest -q
run:       ; gardefou
