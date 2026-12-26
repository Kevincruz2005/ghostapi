;; Adds one report that renders every invoice in the open book with GnuCash's own templates.
;; Loaded by gnucash-cli from GNC_CONFIG_HOME. Output folder comes from GHOSTAPI_HTML_DIR.
(use-modules (gnucash engine) (gnucash app-utils) (gnucash report) (gnucash core-utils) (srfi srfi-1))

(define layouts
  '(("printable" . "5123a759ceb9483abf2182d01c140e8d")
    ("easy" . "67112f318bef4fc496bdc27d106bbda4")
    ("fancy" . "3ce293441e894423a2425d7a22dd1ac6")
    ("tax" . "0769e242be474010b4acf264a5512e6e")))

(define (all-invoices)
  (let* ((book (gnc-get-current-book))
         (accounts (gnc-account-get-descendants-sorted (gnc-get-current-root-account)))
         (receivable (filter (lambda (a) (eqv? (xaccAccountGetType a) ACCT-TYPE-RECEIVABLE)) accounts)))
    (delete-duplicates
     (filter (lambda (i) (not (null? i)))
             (append-map (lambda (a) (map (lambda (s) (gncInvoiceGetInvoiceFromTxn (xaccSplitGetParent s)))
                                          (xaccAccountGetSplitList a)))
                         receivable)))))

(define (render-one guid invoice)
  (let* ((template-options (gnc:report-template-new-options/report-guid guid #f))
         (report-id (gnc:make-report guid template-options)))
    (gnc-set-option (gnc:optiondb template-options) "General" "Invoice Number" invoice)
    (if (gnc-lookup-option (gnc:optiondb template-options) "Display" "Invoice Notes")
        (gnc-set-option (gnc:optiondb template-options) "Display" "Invoice Notes" #t))
    (gnc:report-render-html (gnc-report-find report-id) #t)))

(define (render-all report)
  (let ((folder (getenv "GHOSTAPI_HTML_DIR")) (document (gnc:make-html-document)))
    (for-each
     (lambda (invoice)
       (for-each
        (lambda (layout)
          (call-with-output-file (string-append folder "/" (car layout) "_" (gncInvoiceGetID invoice) ".html")
            (lambda (port)
              (set-port-encoding! port "UTF-8")
              (display (render-one (cdr layout) invoice) port))))
        layouts))
     (all-invoices))
    document))

(gnc:define-report
 'version 1 'name "Print every invoice" 'report-guid "a4c1e7b2f0d94c6b8f5e3a7d12c9b601"
 'options-generator gnc:new-options 'renderer render-all)
