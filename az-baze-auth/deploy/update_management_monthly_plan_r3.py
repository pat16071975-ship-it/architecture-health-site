#!/usr/bin/env python3
import os,socket,sys,json,hashlib,pathlib,sqlite3,subprocess,tempfile,pwd,grp,zlib,base64,stat,time,fcntl,shutil,re
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-pmn+j84Tmf)|zu2}=HAc&G{x~8duHMB(8oRUZlNtf-CI0%pcC0HPULV~*3^2Egaz(j29`~JejL~O+FKJ@&8`xo|0_FOV?BWb&)y1TkWToNZwo;>$Fnf39p@M3?O+}Y{<<F@wrg8u2nBKM+5^R(+Ai-Tx8i04T*3w$jLJbychqkC;0MuE5&d9cv7v^d$0gZwthu6N)vxC>?)yqh76sh4G8kl7dUF!*&DW`WR7!gzV7Md4Hgvsto8ZLObZX%^mid7#DKA`q!J3oMPn`&yoPu?T}W*OqaZTUwH7i)0D6aS-@{Z!^*takxm6EZ1iFeG0vJLOZnNjlImn$kKu=ixc=>SXvr+IgDvRy<Ehz$P+^AWS57F)Ht+9dA6M8%PcV47qJHabLU|Y`NDP14c*Hwb?eZcxyvxlP0P@el<(!O@8!#d>y>T(@O}AsT6;XXh)+ACpSnkG_aB`fF5=F~$>5FCy8B^1pSR$D7qK7AweE1(9~iOO&H}(G)>?P)>TmJA_MpYwCgdqI6v9B=nR93#9-W*R{Ui>or3hRazcbF3fmyUtjr7WVh{WF0H-2HuW-#6`w}Bc&V&`0q>)GC9f2A4BJ2rE$(M=NiZn_FjvWyFDljtUJkrf*7XIEb4rgivhKdbf!IIVV;Eu+BoeBTBB^zIwoFosq+A~nCoBe*yl^!nrO&|t1H>qs@ge-)i5@%*(&)WK4-ua7N=0#5|r08h14AdyuVUN|QnveRsqN5-?ivv#c({$oCJTJ6jWMW78v-7HHokeACKXI3#xOYaZde)o-gHthX8(k0u>@;j%=69#d+S#%dCD7$wO_z(m<Tm;;MKI$GG4o=V9UcWb1Fk`317s&rWY6B<Unk`Zqg%#kJ4q;_?JBNqek(IFq@||NZ5`}CNEYN8Qa1n}A@oc$pzQ$+Nryazz#19P9EI-EaEEhkvDt*Yu3W>GjeBJ-4KX}u3NAE_5Kpt1$!Vb(j5LN@_Ghi`Ca^cfm(*O#X*b)3{p&+s%L9_tItd$c?ketmtYrtGsta^x)rUe7Cb`dhXXJ{=8F6*PtO8!_sg~Qh;T{*5T9WF$k8CjKd@s_j8cX@VSq2G68CcOL#Kh+lAy*3TBBn@J)OQ6cN+bqn(_!4wJSgAZrVzLyV$>SN_+Eq{k_pCF1rGfDS0%Z%B`O>r@Oab=`FO0P`$QEIqqnRl_$KE7200AyR`DzB5fgskcUA728?B%+(XPONLz)$Cq$KNEv9=LCYgZ{}oi>`-9Z-#tzIP7-Dd^sMz?jQ1H=j^Q8KWf4x9svGVC`mI0m|2B&v9MG6W0qo|zHl6cvDsj?9Ha?^+sk2+z-;P(&FR^3@1(1PCRkx@Xx;uQBG3r`t@bnp*}HahU1G7vGpMF6(B{RJy7<HQ<wLxN-V$oCjH58VmOlU^3y53zr?|&H7T125@n3wtz&rX@ektx3bSr=1$>KUreEth}v#SN%&8t7~R9(Oru9Djr@9`(9-qFYK`)p4>fQv|7EKy|muh8cF3m?!$j8`Ja?{Ge}sJNOJSHQH%O(5S_Z|2n-_MVp2pFJ%NZ<5^25>OX74Q`$VAZ754%kAa@AH&ZqiRa-ZT&U-1IJ;(;u3%n)@ev@n1xZ@Q0?aljAn*%s)DMmXW<5|p<SYW{IGE+yGz7VfLU8|L&6~}FG?zc$%hss}vn7Jq&lCDth)e#(iwxkG7w{V<?lJ?_faopL@)lgmAS-XP;1avcv=ltfSpY6+G7E%oZx$}<mf!|x<j;K<1Y+*XYwXk&;bjaO<T`{Q<ox%Nex~UhT<CkSpeUd&T$1_+V=J$xM5S9VO=A9;qbnEYKyx3oF?iXP8y}2y9;mxtmr3p+WOd;JQgaW~eK@}-16$rLybNY2SOCH#TEJi;$mZTM!jaH)Pw(9;(1vIMa&p4mJSm@mY}z7?z-XIwHAvD0x{O4)U0C5l#i;j&&J(9wx}0RVVorbyC9ZI(1Qaf%Y{FF`>oo;M1|hhcMN1I^UwQsbD3a`6LsWzY6om=&!H*A-xWJczt&NZoec1v`NEO(WsKT}cje*dnOORAAhB)H}xdJE#rb6>WaZSbs;);q9hN0_o1gtB)w_DMAduR)4hO+6_p}jS~W;{;@og?M{0B?ZI+_%^Ga|DZ9$(RA$1r8K|CO3fr<hU#xpzpK}276%S7HJNF6NsvJ>0v~n0l5|s=LsBinh0+SjE5#zXgff8kQR^|?dXLjVlNd}Nv;3_31Px`qJgA5_Yih5CB5p*U?7R@gF6sC6eHlw8wwbSP#n`S00`E81s)8ZNdkCb1Th-8w-f0vfMCI0NoGT5cGs=QTTFeg4OSGn-9V><Xt1LLD$`(Fwll4YO@63Y;#Ts9R?9T4Ds18bm(BiW_}((V+MXrpz3opGe6;foV8rZIIP_o@QEX*4zGd;Le#}o+zeZxOd@e)x;(I2x%|C{`>l}mg-5p!<b~HHr$sLV>Hm57dgm<nI_OC#E-S55q5=1$#O3_&J7<CCvbHxX$yNT@A&SPWMKM4he$?+^OG7F=1B-JcRKwz>)>mY*mSDqlxCj+I0t#k;%W&1{R#fr9<!t}EetTX{7g*HqEOqiMoRs#cwBQRJYhaEL$Ep(ALXWikcy6z7kN-*2&y57>;>{v^fW*KFv=4;hVZ!|dRjC+H=+aHV}f*btYJpxFef$jH67#r$i1@AlU=O6<E0}>7L!#=d;&C!OUCPd}ngIgnI`8Le2G$|fUo&?1Y(t(tjw`*#0ZX-|wG~<-p>tDef80g47?tqV4Xi9(TNX21Gon)++PTLdc3mE2>egI}RaI!?V;6XJ5g52g$ZM0p>JV4ca(mfn&yYTfK+?Xo}u#AR=hUNv=JhrsQcagYr!5o9Js^#4}OFzuZ7$m*Fi!_u>aTTDSGy`Key8=t&r9ffInpLuJq>Ut}akMkOLd6<hA{N>#h@zdhrzhGa1WcKXj}SPxAlE>55iF+AF9t-#Qy`XDE`p3~!bJ=k9UOv72!*r(;uxa)v<UnV9f}f9>Lda06@0T7_aLmj0i~yqHxdXQHMBE?IpEmH-GzzuAx!a|%E`S^a7R3RBTQ@w)oiEG;$lMvOhQzIv<n1n_U1?o`HDYKq;h9qL*r%Y@JqYE;0@o)*Nu;;u_KYUe+koL{H3RrEQJhH46&Tg!#fChilpAkIL-1i*`pzXXl~ZUqoUIAt(`1$s|m_%t5>Va3&Z$!bL8An**}ef9$Gj$QpH|2!(Yy|pzo2Pt6U_JiboMx{D>ZH#=HQ!iusC`B<)y!D$%e&*_mq<!`qY5TX%Fg?2Hdzxt-zRtKQFDx8FJKf};4x*S%q>CF<!FjcCSh9w<`Pk3tnwUN>H}1Y$NuU%P9Np>|j4R(4ruru783z5riBlzhuBjf>KjWL|dfA}B|(V6Eu}7I$i_zLvKg$>CM!a)SiQ9-TrW-$*@UnESUjL@?mQpX;4ned6ryJ*zx=fsb^jv-@;UhsSbUgs-80{_lVO*Ux|Y^S^xl)93%AoAP`8^Z%qL|MB^M!SDb5{O`JCW-s@gQh`v%!UL4?g}I-VxS>bxDn-bz83bxd7*tk6*d|tR5O30;Sq*pfRt|w%oYyg*)B$Z8fMgUjM{G(KUJQ0@0g>$XB8l^>=zcqmyx4v((5&n{)rLh{3!mc*y${Io-Um@43l+~oun%*<SZI{k0x&@y&M<sVGGEx*)18ahFig#Pu6;y2bcmB6qRK*u;`Z?Y#H9pYIB{^Roq8!y7N4U5$u$^L=$|5X&Ykld*%r*eodcsp81be4<jKxIU0nDdzyGvtw9a?8|2TQrJ#TIAP0YX9u~GhvyA^mxzyn_ghd+Djrv&!o36rzGTug!8Lvf7pa$q1(JM}Wqk#}4Acz3VeYQg`10hjs76C4^gXuh)Z1iX(C^=+88h(gdyEo--B0#0{LygQUAX<{A|B7k`lBgFOYxzi#rbFjb^GjR$AJTW8lZq1J}$4;HZ5Jxp;0re&}eDXwg3D?+ZGDTK^P9Jq>ks=iIOE3%N1irVykk7BJn+aO*0exo!&t+jCxH<GtPP1_hSXV}C+?Xcf1z~D#02GCmVwt;~9(<~eF}O>Cl3|X*7pO5pH;;<x=QpN`aF<cEUy~97Z-Wz04U38S!88x}73lDlSM35$9UW}<Gbwz$vaW-B%Lm{0Ca9Ai0Xucn%Q>Kzj)OfYte2=a!#MEERsb4j2OH~VWhg5x{AExyU|fukgdDd1WZLk)PLO(M_3_O-aWy1?=K-?tf9v3OcGx8Z&7rYpj4&4g>ImgVf<t%}3h>iXa745|WdgvCqc#OkGQn>PV3c}CtqWHv<?+RGD)KM~mmAXufCwu!Mw22$k962h>fHn2EV;E;m_gG1fIn(ih_!(rT{RRCfoQpiEer~xI#Cda!><qQ+{=Ke%9&En5!iu^O&>W95pKi$|28gqc)*(<oz^CBK+4ykt9e>vx+b^-GSTq15i+L4fqT#&2D=o35lDk<2Eq+?1?jq2MxI?j>u8Hmfctg1L;0O~hyef*zLF`M0(}<&O~@1&z{3>KhagMr>KO4Ghv>=VIVEN}u$ldId_7LUqt`1#m--9eJu0>4!^5Md+Qb&-mubwFb~6G68|zk8s_GIY5t3H>3woSdm<ROJ{*oMmixnMXv4H`CVr5pGoPrDHMN-=^2g2VN6i^C-tns4A6HK}moRbmDnW(KC0Ec%T=wKV}OQOn;6h}Q$J;LQVYaxqNO_d}QJB0Xb>4W+QSOul$xUO2V-ZAFDfh!W=zw8!$^C^J429XItbZ<hiQu8cX5POOM>@Kn+xi8ug<v|Ka9C%VgaCf&0UiPLT#P#<WYT{I2-oyiM<kFkngXX|d5DS<5i!m|qx4=ZduSu7QT_axbgIIT&Ux6o{d+5Po8X0><Bc;9Uj%zGT>jyx(%tio@n1WB96t~4ZSDxu;Zwv0|dwqj%3~m9osea$C*tLpss9INvhIt?_+B~BhEXqe^*^wcbaq$YXEU3Z{h_wvvTRJs#v#-8Wte+L;<x@=`5}*2xvPiaVXLZ>@Z;?7)Z_yYh38rGiFjOs&=e}U7lC>htjK3<xZTX^xk0#|8p;c$?03WmsB@YKU6K#c80l9<%<7k2~tE6>SNmkB*QXwpa>aN5^|9}7TKlFBmPI97Hv9v)I$jgR;QeD=yOrH4Q=*7vcQ+Tyz!`8De-;49e#`j|gsgH4`9Ad5@-hTN4D2ieBFMvf`?}*Ub=_fad2&Z8tu664^@Uk}QL!j48w@A|3`rft=A#Sc)(0zFazRH|HkCQVm%LO84)_5L_s&nl;PlXNC@D1>u?`(>;9p~CSu&dl82adj-j!5X{mcFfT(LG^NeE?`k`%<S5HS9u9*LAAgmGrs>D6QRUAh3Uj4({vmAv?i$=wB9h=GLy&f)JCjyW1Qztic8pR+#uk>MJ9#e&WzMPJM7Qf;s5!(oIf%dkTue7Y8<~TXWOPJXz;V^T4wJ(+sF!eCl}w)WdJV&k_$0=M$L0Fv?MFInPVr(*Bq>cyaiK@2l>1eVXxY8ABp`l<G4YKD$r#&WfJ62j6*q?pL5&{-n`?CkAt;VE(E?@_au;VtbL(vdWty5W|)weI6NxHG(3Kv@k_R=b-E;w3yf;$$&!V-o!eePE6;yXH$VuaF{H>&;`cSG|h%K6W~1pn-gE@7I<Y&g$=7(h8q4@%pA??!vlQqynL1?4-b_|qcG^&G@&OjoQ1Gx%AMQV+Ajya<?xt_MqoJ45K?x-Hh3w}vIdctiooB-Va2|efjfC$c#K*Pb9K_x1D8}lk@Xf9uC@|1@YN6;PPImpM|_~&Ug7Hh4FJGpN2~NADxmQ5Sp+WDOc&a0nPpfdN?#i@To3Uz4lG!p&3&w>fUucwMFr56ccTIeTJ}ZMm%(<Pu#e32;FLT1x)jIUFlFnL7~F(@5YGbg@;Su3HZ3p}j(YRtiMo33&`g#OesqA42kNek+*+M?fFeIJYaF`eRKveEG-E(;(S~2Lc5NO)EiC+0>J7;THTg%nbPG@G@-hRzik29#+Tb43=hFbDJFr*06O>%<fJEWopk;2A*jmuLdJUJ2w@1s0_gLe&!sDa3g%zR((tjCa?n}ecHHu#pPYG{PMw7JMu@BB7$^uWIa`u+-H7J5utxV(KfoUintwb!SAPR%;RFtC($DX$;Zq>Z5x5_uG?`#?Y`iJ$$WY0jZRSfiqa|R^}Uv9orNf*E@Q>h+z?NLwOmmz!WA$_XZ*N^xHXVWUaRcf*lO-rqthK@`c&9fl*0E}8>uq+j<SVe}#DsvH5Eef}a;K*VQkS<&q8FFn5y4i*21pYQZ1(yx;(Za0XI)GgR$}RX9$!#5q$q#Ms!)cLnJ>~G>3|XF`d@?ELhMCzE7ckt67b9xRd?U)7TAEm3%~RlG%q`WFT*SiAr04~0FCc2s(uWt{vm%sFo5k;*$gQl%$76xKkz88~aakngc?l)CUbk9;?bNpkttnXv5E~4#MJw7827wj!jG_-{U^>pOrFZ&=uLeW+v^P4X#g<y_s#;V5XBZd<AS<}LMTa~fL#SR7(3uhmy}CX_NqqccUDOwD{A31!&zTqcBUz3j9Np5s?c>F|SrtzC*p<PeO9tLBzpZz@bJkM}OvQk3kq)rx9d-L-7mLVW4r%S$Nxgfj@J9WggX<k!@=EQ)1L+(d%y0gT5dAXy9@u3{SwUM*5fiY`u?(p@)QcsNTqez7U}l9yaK%y0xBk0{4gF$yZ3*!&KQ4stID%%)9UTtNx_X^|VMOJ6vme}*-0H=%t0Z$S9s?gN5xD*9GRW>nK@=cgbfU=6&yn%AA%>gi6!CODT+fbE=lMqz;T6$hm@HjKopIMa9t=-imNSJ|ng~bOjEro*&yFO>8U;&wEw?0dyqT$6Eek%b&KG_6+-Z>|)m7Z<=$KX!=k&G>pG^3DWi=wgK}yKFDqyL8QN_PT*NTuc_VQ=z;xXvsuTAdPl4WbY@1cwwp;uZ-qDi-B|Kf24QN1W~IRUnjz79K+n4J!>#45n5j4;jjizOM4<HseKy=hRouL=}+88MYgSA7~!+{aik8z)Pl0qbF+Npc+cnG0EB5#38~1gklN%t7hmc`v7e@@r}$B>s#cHJ1$WBR_hMEWp5OT);0C8~nJVTC0f#Nay^l&0oXxo_2bDTxRc`jcZd2P21ddvZeafL^cCKv3E8vULM>yd#$}6TDz^i?d;jb<L3nys0g+y7|0T_6w4R0*vWK5_HuC{wzwnXpnY*+?>y|Vg%LaE0lN>|n1X~??}cexTpXPL)5YV-Q}Y16fRCS+eVTePA`7~J0CqWz4cVovanly<#rf`J%UGQ6!BC%gi*%oS;mSC4oOyiDyC?L6l?LXPe(_k}TAV+dSPf+wlNvbd4ts+m_po#L>I=F_CJa`UQzQK?z}*uRI;Z~El@Rg6s#XE_o%3!6@>4?>nZQQ{)~DU^uy^>)3V<D(!gH=>F&`c(nXuxf%=T5CZXPdUh4pd3Y|huzN;BV52H%881(b@HDv!=lzn9K852HbXQK?&o0WYMJMv$hBygu*<fwGv~VCv%1Oc2dA1HHe1s&vT_RDj6%hq#9c<`Y*>u`C2=A$ZS8vCxkh8&hf$Z><ukbqi`_fBL0nN96Yu9H8nXcuxlks@I-QYR_=C>C(D*%z-$u;KF&nu(Jb*m@&1puzd?|Isa_}1(}fb_8-56J$@fAl<U3=xw=<f``ySGwIuK=lT`SlmOYRu3}+J|_E!g7GX0Y$>T?e2e%H9`%b$xco6^4^9b_9h5*2!yN{q-lH-xA#G~Q&3_=@bqRGEhFXwj#hK&UT#;$AX8oX>F$be1IoH-FuPBs{j(!)%X&<OfkW#qvq8##$82!N}j|!8S<PHeP7W5=lyLMYsTPuiap&Y#8_o7FCCGvPv$Lm&G}>m@1ZODq+aTn)6dYxMTqzgV@=t764;UapmD;t<;uQ;>*r2+KbLFU0yLO_rA%kTibG5IM(hjr*b0<boN>VqDTPM16GkNvl%C0rb|GUb`4;l#dW_P&ighOy=qu+OSPa&cysgu03Tt&Xnz21&oZVUcd^Xbm7--r-iVS}h5sZM={|59tV<TnQ24!|Er7y;;X$w+%re@7AS;1s<F}<n$>k+&8l){hQ*U;C5!0F^?s9;+Rz+-Qa4X;7jL{}7`AXdb4EXzjHds=_t9%i0V3eu0ug0e*XY@q2S!NOL-=J2i5j?|cYYTp9&kbJi7E_Dbxxb327^R%3i&&1t_CwmHVW@lX$;Q3I&It$$)jT^m6x^bR+k<bwWq}vN!C=hK^_?Wmcf1eVQ}08tjZ{V{<J!J3&foL)o@DyoY|{f-Ztmz?NN(F-E>dB@Yb%Ha1YNEtW?{(tZ7ocR<Gv@s<<!<ZT8b-GTFn^%+BJl!b$?CH0v~VATF~HVQ?8?*c25VxckbcIpx*`Gt=u3WK&JvxghSZUwi~2`$o()bip5=3hv}&1l*ZLNzo5jpM=u~!+_~|x9hf;qsvRU1)sUB47Ot%uih~poV7rAdHkZL(Qxz*o(6vpmlR(iiik>l@@QYiyguk2(&`tiX0_}!tViREp@l6Q9#rgHbxlu*EQGu4!p=GnmI491=jVv2K8+8wd-Ld;q_Z@!DQfKGMbr8E(;6FUu+x+R^O}{&IyAVs9U=b&3B~(hlhEx}S8wc6ngYsFVQ2^cuE&k}6@#ul2K*mN;G+np1w`#iVY`OVMz#oa)>zs_#FiI-Gc*xNLj^4&<Lae1IA}wGg)EhRJH5o0O0t0cVY``c0!F+{2Z91|;;o@c=v%Ma|>KBFkc$TEgh<3(OX#}64A+_w$3l+3VB>~e-RiBmJSJ0-kZoD}w&%N1|S~&@Y+6HO!F0nLatt~fFkb`-d6pcxlOOFHJH#c5LLP1>i`*&i%F!70wRmp9bSc1T&Z(HA5Wxd_K0vc23$qYy8(C$>lNitMY*l{1to&kRwZN)Mzb1v|xR$b38%6%ed!_Ldo4sCvLsX)VFEmdUE0DIb6=X~6}dko)@o~~#qpw(0)(UO*eKb2Mc3t9kk)kx45Pd!k>PeJbs>*>?$Tf8u9JM0f5JSiY4To<;_`!eNBXbZK*5@yw{^P;xB9z8BTI|l1@aG^}#<_D@br%i;k$KKMoiU>WMn9FT&7hueuSLH+iRO%q8bCJ^6<wzRGEy$gw1sxlE2Y9&WI!q-<G*?hp-_M$J-k?*X^|w!KqsV`@QuhC~8In9#7bK@Xy|PWk2L99?_PZx;u`x>Wcbqxu$e&`zjQm)g1XS4}Dw8X0`qAQaULW;Pxi?^2A9Y-U6M8$&ED}iG!vGI-(51cZ5tu5q&#?N4X5Cdgt&yhH*SM+71y-*p8+c7Syl{giw7}VR72)8WviyUyclsx@why7Q>x!ROw_z2u*jG+SZIc%7Yq09ONzOpCAL~^b5s8L>aI4Lnv(9L=ue})ze;U2&f@OSrdg4knaS;33VAy-v>vv9E@X`)nGe!5o8FulY1@{g3Z{3kz_m)`7Dz=C@&vxf1bh%-okP1!iUVRw2-M5D)>^#%5dQS3ruK=kKg;(b7s`$$Dn~HQK??+UI1=J^R^DByXzbhjxbykN>Ne-1fl{%x_ecKyhmQ$oKs{uy|5WtXTfUgVGVm@oCdc+4KSdJctf=luq)_P_^L<Ohij%5W3%{4X!*FRB32e`tF6$iMJ>=t)BP-2A_gMF|d_bI}f-m`ThN2I<pS)M6{`^!}<20V*{aO7rS#UIHua4Dq*8eT89t-DNfz1^y)Zsqw9985G`(a{}(sz04p^1}~5SWhi*8Qi(QZf_Me)}CnP24?aOYmbp58Y&X~<OIE8FXv8W5By`zlPF4VU3nmekf-Q0_RaE6R|9tl^^^P<i&4l+x8SaG1cHUxqI-Iz_V3mA-HKq%@g`O3ov#vaQXCmmQ@9i=ASP7BAUIl(yJw00EWN02ARaSlf^nslcSf1IRhk|AW3F!6D(1U6Pj%`QLVHN%D!_UvC|E)4j*MGMjdbELkwJ{G!#g{10(0*=(7JE!V&6Um^~fphN(_H|q-|-UJn29cH^`$OlB`-zEB9emIC?&dbGcb-CUK=>K~#X)jC@q1ZCPyOv7R=|4U#UMi{KDoo32Y%$GiV3oAVo#d^+HW5A&&Q4<wkh)4R?dDG!FGbY+WSYLf+ZbeoQIAh;=p=(wuKKaNu)4R7fR?D;Z^7PNaa)6ZMmfAqHJlaJ5#KIvBRJ*|naN+X^Ku=<olca1m@lJXoX+!~$Au=orQE26Bg+7``G5>dJ7k0^;>&&Lw0@*ITz;CN6uuxpLbugLrw%vXh3rnX!{apF{8a@bvKV71Jx-SuEs$02Es8_i43v@!J8ziE6W#Le1xt&}5Uvj8&d8=yUtw86be3e(Ioae`+bbl<K~$C6PKK~=<bsDr+P?$Qn}2JFoJ9p2~<U7PDwu{?A@LDF~hO&rhXv@p|KYiMTv6(nH|izKOI5N-asMjZ2@ayxppcJpkF+C_X%#<<WkGCx!5BBwf2tA2Fv^lUK1dW+Gxb8^x>!b7<9`r#yWU`g!}g~<Xu`z)wG|KJwfgeMvaI;S#ABvP0W1lAJQC1{dnOP(5JT~-?22HEw8V0md5d;Ue4W*nb&)l(T>rl})OR)NcJ%SKdb%uX>U^7PmJ?%T8O;kb({k^Q3{W#x~0WkpDu%EF6t2#*G5otM}EJdW-eI=7=*0H$E$N0so8WWP$UY!?Dx{j@h4_4+R>^YQX^XLwYug)%VWbtJ!i^n#9h!@7<&A+@FBSuZbLaIwdj@!Aye)TbZA9q?5#yoo?1;7L`4{xXYPh|4h3m(g*0!ob5;D3j$%6(XY;{4PuEpStfxrVL{^*l-awy^Zv-D%mDXoI-pvde<Mn>W+JdjIoS@N{5KlCxHK&!=z%PDyI`f$|v^5?^L*$+&U`3ZNrVBa@_VZpCPLxT)D4;$Ytm|jm*czV<294IM#ao@qiAV5(ZXZMiwdw>f2K8w|nIYFxbNN{6!dByo=hxY6_Qq7FV^j*qiZPFSnMdFE35)=g!IN?#MW>@Sj~ewGysy0nunC6xZd5{?6ReS8|Nj%64q+^MAs{zkmJ@&4AlKeg4nS|NGDX2Hv86)EjkPAe&UC2grv1nx+k+ooC5y=&wr=Eg;ls5GyV0xiFA$Zs=Qr1L5jOadhVfklwmBIrB_;XV3(J&q6Q)Va3ByklnTw+fB-(<jRz(Q%$tv;owx}9)Pv!c(gaKy2CCfW$-XB7*XV2W*%^we(|_^3Q9$RG_zsVQPyD;0|k}j;yPS#TN&#v5Sd15*3)dWWU(kuCqw&7CK?w>#TW3nczgr{9d~({6>`f#N?e=+4b+?_Nw1yse(Gv9-SppdWUwk;f1UY-sXH5Xk9%*osxys)oUHa+(uDtM%KPa6bjis(_w1z8XEj&1YgkK)3w&vS)v73&;P%&Aa6t{_9&ooPnldi2S)+{Q8{4IGC|uVp9azV~9Qlr32WNvCRO)%yB_li<ydEAFr6Uw26bo5<lYPtqIr>$er=q>Hn(7Bf1sxVt)R+oz`Cjo1ty1zMTbf;$PM-E?J`4ozf`WG_^@w8?ZA>Tfw1GuiDzQfHL+gc}qNDG4X;@SqVWvvAW)AmLx3I#Q+3GW^-rK4n#si-)PG1Ta7X}??uhqgTtbXTZ_Y_xzUUtXoaMgO#wIQsioKcg8MsX?);$zbBzUTo~#f$eC)?}R5c@=flL5C>aVAhRwgs6|Qy*6K}_-1o)sN5cSm(pQ#j>1f3HE#kRORSua*X^6yx*Y3A^_^OtqqB2s>u)-KzOAd=`g`7+%^#7MLhoC<Yn+Fgh)M1R=Yf!N@iV<$Ac!X;g1Khbpm>VTL5wwxs`+wJzLb^!2KpH9vGOs)vmQbH2Er9!+Q65(N&q6F?CiE$-{Ya-Wz$_3>tos!Jj0;h;~KrF92N`@cAo8iYPeRinL1b4(*L2;2Nz5Z5)Td=b$;%ycx3Py)q>Sp_xhmadgVb~c-WELAmv%pn&S2##F~MdW$sU>d^xSEJkL&()X--lo9h<k3ZUKUGu3W=5peU%FSc40N&t?k7!?{o;7dy%fWtOa8tk~&Jvkb=hp#&Qm-VBEumHt5zb>`9=aFUh&aWqr03Q5I%GR5Bj636AkkceJePA4Bch3WqxY#8?X2VN7fK%43=xv-=en@+_T&x#!EAL^Da_b~WFpsoykG^gW->v(C-yCMR<00_Ryn7_9sKVIP;?o*pmw46)%vMto*c}X|*unebVR!VZTVpn=$pJ;erQxbXd|l+Ds>eAcv7RqrBuX(@`Wn$M_D1My#<OYg$O^J^OCNT}o!&_W9L7RbXdq=cVKqjoq0Wl;<EKq(uC)uA?i(0QiZSvSmE5&uFXx+xGdVBx<b)0sfPl!|CEWx{rr<WJUB*}N9A9e%TJYiK(U4MedCR{9B7-bR5om#Ux|QNH6=dOVCuVctDS1Gy&o4i%@(Nb<82D!$m+0SG(o91^C|qRy`?oKAE5M>;zVSf?ac0Er)C+yUyJ%<WH1Sx%gkmLGvB87koZT`<M?dwX_wv<Puh5B?jU4hZzDT_q>!`wW{@T(zC%6QNt9<=FWg%*M6#P_&m}AA^IKW`S!3NXB%Y1#+v-vI9ARH`69KCum=nRh#oAI!7IIbdthiE(H{uq^QS#@+x%I~@4DOEi*vWO}-<Eq+QV_oiS4pJZUS*c_`px0Y3x;798vr%dUp*6fdmf((pIp_9bnfb=QlcqPuR6&uN3*M7b=6;S}_c_2^qml?WXD-fLll{5vqika7qKjFR;^^LDsb8>dFQWy#g=nFf+YDv~+BOI!3>?ZS?ddb7iGS~$&nFh{<a5KzIN|ewLHbK7t_w40<=M1iv3}7$7UvC`$c=rDjF0SPe4BYGWr2{(im8GSLH36n=z3A4PioADHK<N8T)uZXQ|H#ADGFgSXAL*3^kDAKuGThO4}YCGQX3at_cBVRxWeqB*VmkvV$r2+k3oj(g648@v*(S6$A`*Bv+T?78N08*xLW(((!t^%oq!{7crqBh9(LEtV-opPM+v{&7hie4)5PCu;9^y#2n1D9oKGrk@I>*AQyK4m1D;bEN0s^;I&tJK6Xe2nk+r3gd>fT>U4f{27*NBNChXM90XL5*UOhya&hcecy|0{dse$R0x!>@f`00AJ@!J)$<E$vyRi~K_Z>iX2?nZS{D)1c%8aoAjL1f}uit2gx^0?l{2%3{Bd1z%q3!d8FJd2X}<$*S9d<bbji;Od9rx%?g@V<_^)uC6XXYEAn|HTONtrqdOPx9C7C!NI~US8#b7N<VyN@INjzY{gxrxhzmX+QpE11}QIzTJ^WUjq}l?DziM>%RHxaUda&rzF<Xh)KLDYgHQ;w6oXGK{M4-O$ZTXpSAX^XRT+}_pM#{_nC>?xd;7sr-Roc6<JZ?&!`#Jt87b^Vif-~xf(KCR!P;vqgO!UH?mSn-$Du4()YCroTBE73!{Kd+~MHOi0;mYgQM5%eylB)k_(|PVBp1~SoI9{d4~VZIp_Q%6|U)RN>|Qpb@HxBPLWk?eA3%<`2;tB;vN3R$tT`uMJLp&%>=lhm0@_1PYqNd#S8Fg&bR-ztwQ=uQ5G*g$<xd+afEswV)-JA3!V$E?z(hXw%$g!#{i67dI?smSUtyky&cGf-kLKQSba~{(yvsJ^9N;NdUI*Fv;B*={lT5ci`MoZ-N{qk3S^x_@!y=X)Jg#&pBXC-X<$`L`ZxB4@Gma5p{L1~ZZV`<FFcnpDfIiPQkWgwg}Jf!43A*{^#1`_4;Dc')).decode())
ROOT=pathlib.Path('/opt/az-baze-auth')
SERVICE='az-baze-auth.service'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def status():return subprocess.run(['systemctl','is-active','--quiet',SERVICE]).returncode==0
def health():
    import http.client
    for _ in range(25):
        c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
        try:
            if status():
                c.request('GET','/health',headers={'Host':'az-baze.ru'})
                if c.getresponse().status==200:return
        except (OSError,http.client.HTTPException):pass
        finally:c.close()
        time.sleep(1)
    raise RuntimeError('AZ_HEALTH_FAILED')
def audit(mode,candidate):
    pid=int(subprocess.check_output(['systemctl','show',SERVICE,'-p','MainPID','--value'],text=True).strip())
    need(pid>1,'SERVICE_PID_MISSING')
    env=(pathlib.Path('/proc')/str(pid)/'environ').read_bytes();settings={}
    for entry in env.split(b'\0'):
        if b'=' not in entry:continue
        k,v=entry.split(b'=',1)
        if k.startswith((b'AZBAZE_',b'AZ_BAZE_',b'AZ_',b'IDENT_')):
            try:settings[k.decode()]=v.decode()
            except UnicodeError:pass
    del env
    dbpath=pathlib.Path(settings.get('AZBAZE_DB','/var/lib/az-baze/auth.db'))
    need(dbpath.is_absolute() and dbpath.is_file(),'AUTH_DB_NOT_FOUND')
    uid=pwd.getpwnam('azadmin').pw_uid;gid=grp.getgrnam('www-data').gr_gid
    with tempfile.TemporaryDirectory(prefix='az-readonly-r6-') as tmp:
        d=pathlib.Path(tmp);os.chmod(d,0o700);dest=d/'auth-copy.db'
        src=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True,timeout=10);out=sqlite3.connect(str(dest),timeout=10)
        try:src.execute('PRAGMA query_only=ON');src.backup(out)
        finally:out.close();src.close()
        os.chmod(dest,0o600);os.chown(dest,uid,gid)
        def write(p,b):
            p.write_bytes(b);os.chmod(p,0o600);os.chown(p,uid,gid)
        for name in ('sandbox.py','shadow.py','xlsx_memory.py'):write(d/name,PAYLOAD[name].encode())
        
        if mode=='PREFLIGHT':
            for name in ('report_storage.py','index.html'):write(d/name,candidate[name])
        write(d/'probe-file',b'probe');write(d/'credentials-test.key',base64.urlsafe_b64encode(os.urandom(32))+b'\n')
        os.chown(d,uid,gid)
        prefix=['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B']
        print('AZ_MONTHLY_PLAN_SHADOW_BEGIN='+mode+'; NO_PRODUCTION_WRITES',flush=True)
        r=subprocess.run(prefix+[str(d/'shadow.py'),str(d),mode],cwd=ROOT,input=json.dumps(settings),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,errors='replace')
        del settings
        prefixes=('AZ_AUDIT_KERNEL_ISOLATION=','AZ_R6_XLSX_SCRATCH=','AZ_AUDIT_INSTALLED_APP=','AZ_MONTHLY_PLAN_')
        lines=[l for l in r.stdout.splitlines() if l.startswith(prefixes)]
        for line in lines:print(line,flush=True)
        need(r.returncode==0 and any(l.startswith('AZ_MONTHLY_PLAN_SHADOW=PASS;') for l in lines),'SHADOW_TEST_FAILED; SEE_RESULTS')
    print('AZ_MONTHLY_PLAN_SHADOW_COMPLETE; AUTH_COPY_REMOVED; NO_REAL_ACCOUNTS; NO_PRODUCTION_WRITES',flush=True)








def atomic_replace(path,content,st):
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.retail-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));os.fchown(f.fileno(),st.st_uid,st.st_gid)
            f.write(content);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        dfd=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(name):os.unlink(name)



SITE=pathlib.Path('/var/www/az-baze.ru/reports')
def path_for(name):return (ROOT if name.endswith('.py') else SITE)/name
def file_bytes(p):
    need(p.is_file() and p.resolve()==p and not p.is_symlink(),'FILE_PATH_INVALID '+p.name)
    return p.read_bytes()
def digest(b):return hashlib.sha256(b).hexdigest()
def verify_paths(expected):
    for p,h in expected.items():
        if h is None:need(not os.path.lexists(p),'UNEXPECTED_FILE '+p.name)
        else:need(digest(file_bytes(p))==h,'RUNTIME_HASH_CHANGED '+p.name)
BASE={
    'report_storage.py':'91af9a91334d3cceeda95f809ffd3e3e1f0e2a82f8834ae8a1fff858ef9390c4',
    'index.html':'5080a726fcd4fb25e54da3ee0933c646f2aab3128342854b532ae95398685d18',
    'period-view.js':'ccbe2d7cd8b824c3cc0ab7ad382d2087819c3ea2f4e06af6a7d855cffe53d1ec',
    'retail_report.py':'27b9d3275f85c7a4c9828845a670f257aa7e4477244e2e5fbce86c6b46b72d48',
    'management-retail-paid.js':'616173b8c587b3ad975349d6a45b66e51e9191a2f1307b4a96fe169f5f030d6b',
    'ident_retail.py':'5b3812ce38e43f42e82f6307b41c2f6b51f10a3b37a8bb17eb4aefeaacd8bfd2',
}
def main():
    need(os.geteuid()==0 and socket.gethostname().split('.')[0]=='vdska','WRONG_HOST_OR_USER')
    health()
    names=('report_storage.py','index.html','period-view.js')
    addition='management-monthly-plan.js'
    paths={n:path_for(n) for n in (*names,addition)}
    original={n:file_bytes(paths[n]) for n in names}
    stats={n:paths[n].stat() for n in names}
    protect_names=('retail_report.py','management-retail-paid.js','ident_retail.py','ident_az_reports.py','ident_az_v2.py','ident_ztl.py','az_readonly_access.py','completed_visit_totals.py','cash_payments.py','server.py','app.py','management-ident-daily.js','doctor-balance.js')
    protected={path_for(n):digest(file_bytes(path_for(n))) for n in protect_names}
    for n in protect_names:
        if n in BASE:need(protected[path_for(n)]==BASE[n],'PROTECTED_RETAIL_SOURCE_CHANGED '+n)
    if os.path.lexists(paths[addition]):
        need(file_bytes(paths[addition])==PAYLOAD[addition].encode(),'UNKNOWN_EXISTING_PLAN_MODULE')
        need(b'managementMonthlyPlans=management_monthly_plans(),' in original['report_storage.py'] and b'azManagementMonthlyPlan?.configure(payload.managementMonthlyPlans)' in original['report_storage.py'] and b'management-monthly-plan.js?v=20270102-r3' in original['index.html'] and b'azManagementMonthlyPlan?.dateValue(' in original['period-view.js'],'INCOMPLETE_PRIOR_INSTALL')
        audit('INSTALLED',{})
        print('AZ_MONTHLY_PLAN_R3=ALREADY_INSTALLED; REAUDIT_PASS; NO_RESTART',flush=True)
        return
    initial={**protected,**{paths[n]:BASE[n] for n in names},paths[addition]:None}
    verify_paths(initial)
    ns={};exec(compile(PAYLOAD['patch_runtime.py'],'patch_runtime.py','exec'),ns)
    candidate={n:ns[f](original[n].decode()).encode() for n,f in zip(names,('report','index','period'))}
    candidate[addition]=PAYLOAD[addition].encode()
    for n in names:print('BASE_SHA256 '+n+'='+initial[paths[n]],flush=True)
    compile(candidate['report_storage.py'],'report_storage.py','exec')
    if shutil.which('node'):
        js=[candidate['period-view.js'],candidate[addition]]
        js.extend(m.encode() for m in re.findall(r'<script>(.*?)</script>',candidate['index.html'].decode(),re.S))
        for source in js:subprocess.run(['node','--check','-'],input=source,check=True,timeout=30)
        print('JAVASCRIPT_SYNTAX=PASS',flush=True)
    else:print('JAVASCRIPT_SYNTAX=LOCAL_PRETEST; NODE_NOT_INSTALLED_ON_SERVER',flush=True)
    audit('PREFLIGHT',candidate)
    verify_paths(initial);health()
    print('AZ_MONTHLY_PLAN_PREFLIGHT=PASS; SAVED_PLAN; FACT_AND_RETAIL_VALUES_IDENTICAL; DASHBOARD_UNCHANGED; NO_PRODUCTION_WRITES',flush=True)
    backup=pathlib.Path(tempfile.mkdtemp(prefix='monthly-plan-r3-',dir='/var/backups/az-baze'))
    os.chmod(backup,0o700)
    for n in names:
        (backup/n).write_bytes(original[n]);os.chmod(backup/n,0o600)
    print('BACKUP='+str(backup),flush=True)
    committed=[]
    final={**protected,**{paths[n]:digest(b) for n,b in candidate.items()}}
    try:
        verify_paths(initial)
        for n in (addition,'period-view.js','index.html','report_storage.py'):
            verify_paths({paths[n]:initial[paths[n]]})
            st=stats[n] if n in stats else stats['index.html']
            committed.append(n)
            atomic_replace(paths[n],candidate[n],st)
        verify_paths(final)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();verify_paths(final)
        audit('INSTALLED',{})
        verify_paths(final);health()
    except BaseException:
        for n in reversed(committed):
            p=paths[n]
            if n in original:
                if p.is_file() and sha(p)==digest(candidate[n]):atomic_replace(p,original[n],stats[n])
                elif p.is_file() and sha(p)==digest(original[n]):pass
                else:raise RuntimeError('ROLLBACK_UNKNOWN_FILE '+n)
            elif os.path.lexists(p):
                need(p.is_file() and not p.is_symlink() and sha(p)==digest(candidate[n]),'ROLLBACK_UNKNOWN_FILE '+n)
                p.unlink()
        verify_paths(initial)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();print('AZ_MONTHLY_PLAN_ROLLBACK=PASS',flush=True);raise
    for n in candidate:print('RUNTIME_SHA256 '+n+'='+final[paths[n]],flush=True)
    print('AZ_MONTHLY_PLAN_R3=PASS; INDEPENDENT_PLAN; EXISTING_DUE_FORMULA; NO_VIRTUAL_FACT_ROWS; RETAIL_FINANCIAL_ALGORITHMS_RIGHTS_DATA_UNCHANGED; ONLY_AZ_SERVICE_RESTARTED; SERVICE_ACTIVE; BROWSER_VISUAL_NOT_RUN',flush=True)
if __name__=='__main__':main()
