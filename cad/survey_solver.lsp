;;; Survey Solver T11 development adapter. All drawing input is read-only.

(defun svt11:path (dir name)
  (strcat (vl-string-right-trim "\\/" dir) "/" name))

(defun svt11:quote-path (path)
  (strcat "\"" path "\""))

(defun svt11:source-option ()
  (if (= (getvar "DWGTITLED") 1)
    (strcat " --source " (svt11:quote-path (strcat (getvar "DWGPREFIX") (getvar "DWGNAME"))))
    ""))

(defun svt11:num (value / token)
  (setq token (vl-string-translate "," "." (rtos value 2 14)))
  (cond
    ((= (substr token 1 1) ".") (strcat "0" token))
    ((= (substr token 1 2) "-.") (strcat "-0" (substr token 2)))
    (t token)))

(defun svt11:positive-decimal (token / pos ch digits dot valid)
  ;; Validate the original lexical value without re-rounding the measurement.
  (setq pos 1 digits 0 valid (and (> (strlen token) 0) (<= (strlen token) 64)))
  (while (and valid (<= pos (strlen token)))
    (setq ch (substr token pos 1))
    (cond
      ((and (= ch ".") (> digits 0) (< pos (strlen token)) (not dot))
       (setq dot t))
      ((and (>= (ascii ch) 48) (<= (ascii ch) 57)) (setq digits (1+ digits)))
      (t (setq valid nil)))
    (setq pos (1+ pos)))
  (and valid
       (or (= (strlen token) 1) (/= (substr token 1 1) "0")
           (= (substr token 2 1) "."))
       (> (atof token) 0.0)))

(defun svt11:edges (entity / data flags items pts item invalid)
  (setq data (entget entity))
  (cond
    ((= (cdr (assoc 0 data)) "LINE")
     (list (list (cdr (assoc 10 data)) (cdr (assoc 11 data)))))
    ((= (cdr (assoc 0 data)) "LWPOLYLINE")
     (setq flags (cdr (assoc 70 data)))
     (if (and (= (logand flags 1) 1) (= (cdr (assoc 90 data)) 4))
       (progn
         (foreach item data
           (cond
             ((and (= (car item) 42) (/= (cdr item) 0.0)) (setq invalid t))
             ((= (car item) 10)
              (setq pts (cons (trans (append (cdr item)
                                     (list (cond ((cdr (assoc 38 data))) (t 0.0))))
                                    entity 0) pts)))))
         (if (not invalid)
           (mapcar 'list pts (append (cdr pts) (list (car pts))))))))))

(defun svt11:rectangle (edges / pts p minx miny maxx maxy corners accepted a b side edge used valid)
  (if (= (length edges) 4)
    (progn
      (setq pts (apply 'append edges) valid t)
      (foreach p pts
        (if (/= (caddr p) 0.0) (setq valid nil)))
      (setq minx (apply 'min (mapcar 'car pts))
            maxx (apply 'max (mapcar 'car pts))
            miny (apply 'min (mapcar 'cadr pts))
            maxy (apply 'max (mapcar 'cadr pts))
            corners (list (list minx miny 0.0) (list maxx miny 0.0)
                          (list maxx maxy 0.0) (list minx maxy 0.0))
            accepted (mapcar 'list corners (append (cdr corners) (list (car corners)))))
      (if (and valid (< minx maxx) (< miny maxy))
        (progn
          (foreach side accepted
            (setq a (car side) b (cadr side))
            (foreach edge edges
              (if (or (equal edge (list a b)) (equal edge (list b a)))
                (setq used (cons edge used)))))
          (if (= (length used) 4) corners))))))

(defun svt11:pick-boundary (label / selection index entity data pieces edges originals valid)
  (princ label)
  (setq selection (ssget '((0 . "LINE,LWPOLYLINE") (410 . "Model"))))
  (if (and selection (member (sslength selection) '(1 4)))
    (progn
      (setq index 0 valid t)
      (repeat (sslength selection)
        (setq entity (ssname selection index)
              data (entget entity)
              pieces (svt11:edges entity))
        (if (or (null pieces) (and (= (sslength selection) 4)
                                   (/= (cdr (assoc 0 data)) "LINE")))
          (setq valid nil)
          (setq edges (append edges pieces) originals (cons data originals)))
        (setq index (1+ index)))
      (if (and valid (setq pieces (svt11:rectangle edges)))
        (list pieces originals)))))

(defun svt11:inside (inner outer)
  (and (< (caar outer) (caar inner))
       (< (cadar outer) (cadar inner))
       (< (car (nth 2 inner)) (car (nth 2 outer)))
       (< (cadr (nth 2 inner)) (cadr (nth 2 outer)))))

(defun svt11:current-p (/ data same)
  (setq same (and svt11:refs (= (getvar "TILEMODE") 1)
                  (= (getvar "INSUNITS") 4)
                  (equal svt11:drawing (list (getvar "DWGPREFIX") (getvar "DWGNAME")))))
  (foreach data svt11:originals
    (if (not (equal data (entget (cdr (assoc -1 data))))) (setq same nil)))
  same)

(defun svt11:new (/ inner outer)
  (cond
    ((/= (getvar "TILEMODE") 1) (princ "\nOpen the Model tab first."))
    ((/= (getvar "INSUNITS") 4) (princ "\nSet confirmed millimetre units on the test copy before SVNEW."))
    ((and svt13:installed svt11:measurements
          (not (svt13:replace-project-p)))
     (princ "\nKept the current recording session."))
    ((not (setq inner (svt11:pick-boundary "\nSelect the inner closed rectangle or its four LINEs. ")))
     (princ "\nInner boundary is not a closed orthogonal WCS XY rectangle."))
    ((not (setq outer (svt11:pick-boundary "\nSelect the outer closed rectangle or its four LINEs. ")))
     (princ "\nOuter boundary is not a closed orthogonal WCS XY rectangle."))
    ((not (svt11:inside (car inner) (car outer)))
     (princ "\nThe outer boundary must strictly enclose the inner boundary."))
    (t
     (setq svt11:refs (mapcar 'cons '("P1" "P2" "P3" "P4" "P5" "P6" "P7" "P8")
                          (append (car inner) (car outer)))
           svt11:originals (append (cadr inner) (cadr outer))
           svt11:inner-count (length (cadr inner))
           svt11:drawing (list (getvar "DWGPREFIX") (getvar "DWGNAME"))
           svt11:measurements nil svt11:job nil svt13:history nil
           svt15:config nil svt15:confirmation nil svt15:datum nil svt15:layout nil)
     (redraw)
     (princ "\nRectangle created in memory. P1 is the inner lower-left datum. Use SVM to record field measurements.")))
  (princ))

(defun svt11:reference (point / ref nearest best distance2 ambiguous radius)
  (setq point (trans point 1 0)
        radius (* 8.0 (/ (getvar "VIEWSIZE") (cadr (getvar "SCREENSIZE")))))
  (foreach ref svt11:refs
    (setq distance2 (distance (list (car point) (cadr point)) (list (cadr ref) (caddr ref))))
    (cond
      ((or (null best) (< distance2 best))
       (setq best distance2 nearest ref ambiguous nil))
      ((= best distance2) (setq ambiguous t))))
  (if (and (not ambiguous) (<= best radius)) nearest))

(defun svt11:measure (/ first second ref-a ref-b axis kind value prompt index reading)
  (if (not (svt11:current-p))
    (princ "\nRun SVNEW on an unchanged millimetre source rectangle first.")
    (while
      (setq first (getpoint "\nPick first reference corner or press Enter to finish: "))
      (cond
        ((not (setq ref-a (svt11:reference first))) (princ "\nPick an unambiguous source corner."))
        ((not (setq second (getpoint "\nPick second reference corner: ")))
         (princ "\nNo reading added."))
        ((not (setq ref-b (svt11:reference second))) (princ "\nPick an unambiguous source corner."))
        ((equal ref-a ref-b) (princ "\nChoose two different reference points."))
        (t
         (initget "X Y")
         (setq axis (getkword "\nMeasured projection [X/Y] <X>: ")
               axis (if (equal axis "Y") "y" "x")
               index (if (= axis "y") 2 1))
         (cond
           ((= (nth index ref-a) (nth index ref-b))
            (princ "\nThe selected references share this rectangle axis coordinate."))
           (t
            (if (> (nth index ref-a) (nth index ref-b))
              (setq prompt ref-a ref-a ref-b ref-b prompt))
            (initget "Clear Span Thickness Offset")
            (setq kind (getkword "\nReading type [Clear/Span/Thickness/Offset] <Clear>: ")
                  kind (if kind (strcase kind t) "clear")
                  prompt (strcat "\nMeasured positive millimetres for " (car ref-a) " to " (car ref-b) ": ")
                  value (getstring t prompt))
            (if (not (svt11:positive-decimal value))
              (princ "\nA positive decimal is required. No reading added.")
              (progn
                (setq reading (list axis (car ref-a) (car ref-b) value kind))
                (if svt13:installed
                  (svt13:record reading)
                  (progn
                    (setq svt11:measurements (append svt11:measurements (list reading))
                          svt11:job nil)
                    (redraw)))
                (princ (strcat "\nRecorded M" (itoa (length svt11:measurements))
                               " " value " mm (field reading)."))))))))))
  (princ))

(defun svt11:json-string (text) (strcat "\"" text "\""))

(defun svt11:measurement-json (index row)
  (strcat "{\"id\":\"M" (itoa index) "\",\"axis\":" (svt11:json-string (car row))
          ",\"from\":" (svt11:json-string (cadr row)) ",\"to\":" (svt11:json-string (caddr row))
          ",\"value_mm\":" (nth 3 row) ",\"kind\":" (svt11:json-string (nth 4 row))
          (if (nth 5 row) (strcat ",\"confidence\":" (svt11:json-string (nth 5 row))) "")
          "}"))

(defun svt11:write-handles (stream / data count separator)
  (write-line ",\"cad_rectangle_handles\":{\"inner\":[" stream)
  (setq count 0)
  (foreach data svt11:originals
    (if (= count svt11:inner-count)
      (progn (write-line "],\"outer\":[" stream) (setq separator nil)))
    (if separator (write-line "," stream))
    (write-line (svt11:json-string (cdr (assoc 5 data))) stream)
    (setq count (1+ count) separator t))
  (write-line "]}" stream))

(defun svt11:write-project (path / stream datum index row separator)
  (if (setq stream (open path "w"))
    (progn
      (setq datum (if svt15:datum svt15:datum
                   (mapcar 'svt11:num (list (cadar svt11:refs) (caddar svt11:refs))))
            index 0)
      (write-line "{\"units\":\"mm\"," stream)
      (if svt15:config (write-line (strcat "\"config\":" svt15:config ",") stream))
      (if svt15:layout
        (write-line (strcat svt15:layout ",") stream)
        (progn
      (write-line (strcat "\"datum\":{\"point\":\"P1\",\"x\":" (car datum)
                          ",\"y\":" (cadr datum) "},") stream)
      (write-line "\"rectangle\":{\"inner\":[\"P1\",\"P2\",\"P3\",\"P4\"],\"outer\":[\"P5\",\"P6\",\"P7\",\"P8\"],\"walls\":[\"W1\",\"W2\",\"W3\",\"W4\"]}," stream)
        ))
      (write-line "\"measurements\":[" stream)
      (foreach row svt11:measurements
        (setq index (1+ index))
        (if (not (nth 6 row))
          (progn
            (if separator (write-line "," stream))
            (write-line (svt11:measurement-json index row) stream)
            (setq separator t))))
      (write-line "],\"sketch\":{" stream)
      (setq index 0)
      (foreach row svt11:refs
        (if (> index 0) (write-line "," stream))
        (setq index (1+ index))
        (write-line (strcat (svt11:json-string (car row)) ":[" (svt11:num (cadr row)) ","
                           (svt11:num (caddr row)) "]") stream))
      (write-line "}" stream)
      (if svt11:inner-count (svt11:write-handles stream))
      (if svt13:installed (svt13:write-state stream))
      (write-line "}" stream)
      (close stream)
      t)))

(defun svt11:solve (/ job python runner root)
  (setq python (if (= (type *sv-python*) 'STR) (findfile *sv-python*))
        runner (if (= (type *sv-cad-root*) 'STR)
                 (findfile (svt11:path *sv-cad-root* "cad/run_bridge.py")))
        root (if (and (= (type *sv-job-root*) 'STR) (vl-file-directory-p *sv-job-root*))
               *sv-job-root*))
  (cond
    ((not (svt11:current-p)) (princ "\nRun SVNEW on an unchanged millimetre source rectangle first."))
    ((not (and python runner root))
     (princ "\nConfigure *sv-python*, *sv-cad-root* and *sv-job-root* using cad/README.md."))
    (t
     (setq job (vl-filename-mktemp "survey-job-" root ""))
     (cond
       ((not (vl-mkdir job)) (princ "\nCould not create a unique job directory."))
       ((not (svt11:write-project (svt11:path job "project.json")))
        (princ "\nCould not write the project."))
       ((not (startapp python (strcat (svt11:quote-path runner) " " (svt11:quote-path job)
                                    (svt11:source-option))))
        (princ "\nCould not start the local Python process."))
       (t
        (setq svt11:job job)
        (redraw)
        (princ (strcat "\nStarted local solve. Use SVPREVIEW when ready. Job: " job))))))
  (princ))

(defun svt11:split-tsv (line / start pos entries)
  (setq start 0)
  (while (setq pos (vl-string-search (chr 9) line start))
    (setq entries (cons (substr line (1+ start) (- pos start)) entries) start (1+ pos)))
  (reverse (cons (substr line (1+ start)) entries)))

(defun svt11:preview (/ stream header row line points p1 p2 count valid edges)
  (cond
    ((not (and (svt11:current-p) svt11:job)) (princ "\nRun SVS for the current readings first."))
    ((not (findfile (svt11:path svt11:job "response.json")))
     (princ (strcat "\nNo completed response yet. If Python failed, check this job directory: " svt11:job)))
    ((not (setq stream (open (svt11:path svt11:job "preview.tsv") "r")))
     (princ (strcat "\nPreview unavailable. Inspect response.json in " svt11:job)))
    (t
     (setq line (read-line stream)
           header (if line (svt11:split-tsv line))
           valid (and (= (length header) 2) (= (car header) "STATUS"))
           count 0)
     (while (setq line (read-line stream))
       (setq row (svt11:split-tsv line))
       (if (and (= (length row) 5) (= (car row) "LINE")
                (setq points (mapcar '(lambda (token) (distof token 2)) (cdr row)))
                (not (member nil points)))
         (setq p1 (list (car points) (cadr points) 0.0)
               p2 (list (caddr points) (nth 3 points) 0.0)
               count (1+ count))
         (setq valid nil))
       (if valid
         (setq edges (cons (list p1 p2) edges))))
     (close stream)
     (redraw)
     (if valid
       (progn
         (foreach row edges
           (grdraw (trans (car row) 0 1) (trans (cadr row) 0 1) 5 0))
         (princ (strcat "\n" (cadr header) ": " (itoa count)
                        " unconfirmed viewport edges. Report: " svt11:job "/response.json")))
       (princ "\nInvalid preview response. No edges displayed."))))
  (princ))

(defun svt11:install (/ commands name conflicts)
  (setq commands '("SVNEW" "SVM" "SVS" "SVPREVIEW"))
  (if (not svt11:installed)
    (progn
      (foreach name commands
        (if (or (getcname (strcat "_" name)) (getcname name)
                (car (atoms-family 1 (list (strcat "C:" name)))))
          (setq conflicts (cons name conflicts))))
      (if conflicts
        (progn (princ "\nSurvey Solver commands already in use: ") (prin1 (reverse conflicts)))
        (progn
          (eval '(defun c:SVNEW () (svt11:new)))
          (eval '(defun c:SVM () (svt11:measure)))
          (eval '(defun c:SVS () (svt11:solve)))
          (eval '(defun c:SVPREVIEW () (svt11:preview)))
          (setq svt11:installed t)
          (princ "\nSurvey Solver development commands: SVNEW, SVM, SVS, SVPREVIEW.")))))
  (princ))

(svt11:install)
